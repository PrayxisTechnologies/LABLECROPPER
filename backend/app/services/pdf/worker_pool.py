"""Multi-process PDF chunk worker architecture for parallel inspection and cropping.

Rules strictly enforced here:
- PyMuPDF (`fitz`) documents/pages are NEVER shared across process boundaries.
- Each worker process opens its own source PDF file(s) from disk and writes an
  independent temporary cropped vector PDF (`chunk_*.pdf`).
- Main process merges completed worker PDFs in sequence using C-level `insert_pdf()`.
- Supports configurable worker count capped safely for system RAM stability.
"""

from concurrent.futures import ProcessPoolExecutor
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import fitz  # PyMuPDF

from app.core.config import get_settings
from app.core.logging import logger
from app.services.pdf.courier_sorter import courier_sorter_service
from app.services.pdf.cropper import pdf_cropper_service
from app.services.pdf.inspector import pdf_inspector
from app.services.pdf.invoice_detector import invoice_detector_service
from app.services.pdf.waybill_extractor import extract_waybill_id
from app.services.picklist.generator import picklist_generator_service


_PROCESS_POOL: Optional[ProcessPoolExecutor] = None
_PROCESS_POOL_WORKERS: int = 0


def resolve_worker_count(total_pages: int = 0, total_files: int = 1) -> int:
    """Resolve safe configurable worker count based on CPU cores and workload size."""
    settings = get_settings()
    cpu_cores = os.cpu_count() or 2
    max_cap = max(1, int(getattr(settings, "PDF_MAX_WORKERS", 4) or 4))

    configured = getattr(settings, "PDF_WORKER_COUNT", None)
    if configured is not None and int(configured) > 0:
        target = min(max_cap, int(configured))
    else:
        # Initially 3-4 workers on multi-core hosts without overloading RAM
        target = min(max_cap, max(1, min(4, cpu_cores)))

    # Avoid spawning overhead on very small batches (<= 10 pages & <= 2 files)
    if total_pages > 0 and total_pages <= 10 and total_files <= 2:
        return 1
    return max(1, target)


def get_process_pool(max_workers: int) -> Optional[ProcessPoolExecutor]:
    """Lazily obtain a reusable ProcessPoolExecutor; returns None if multiprocessing is restricted."""
    global _PROCESS_POOL, _PROCESS_POOL_WORKERS
    if max_workers <= 1:
        return None
    if _PROCESS_POOL is not None and _PROCESS_POOL_WORKERS == max_workers:
        return _PROCESS_POOL
    if _PROCESS_POOL is not None:
        try:
            _PROCESS_POOL.shutdown(wait=False)
        except Exception:
            pass
        _PROCESS_POOL = None

    try:
        _PROCESS_POOL = ProcessPoolExecutor(max_workers=max_workers)
        _PROCESS_POOL_WORKERS = max_workers
        return _PROCESS_POOL
    except Exception as exc:
        logger.warning("ProcessPoolExecutor unavailable (%s); falling back to single-process chunks.", str(exc))
        _PROCESS_POOL = None
        _PROCESS_POOL_WORKERS = 0
        return None


def shutdown_process_pool() -> None:
    """Cleanly terminate the shared worker pool on application shutdown."""
    global _PROCESS_POOL, _PROCESS_POOL_WORKERS
    if _PROCESS_POOL is not None:
        try:
            _PROCESS_POOL.shutdown(wait=True, cancel_futures=True)
        except Exception:
            pass
        _PROCESS_POOL = None
        _PROCESS_POOL_WORKERS = 0


def process_pdf_chunk_worker(task: Dict[str, Any]) -> Dict[str, Any]:
    """Worker entrypoint executed in a separate OS process (or in-process fallback).

    Opens assigned source PDF slice(s), validates & inspects each page ONCE, crops labels
    into an independent worker temp PDF, and returns compact JSON-serializable metadata.
    """
    chunk_id: int = int(task["chunk_id"])
    slices: List[Dict[str, Any]] = task["slices"]
    chunk_pdf_path: str = task["chunk_pdf_path"]
    remove_invoice: bool = bool(task.get("remove_invoice", True))
    tight_crop: bool = bool(task.get("tight_crop", False))
    fixed_4x6: bool = bool(task.get("fixed_4x6", False))

    worker_doc = fitz.open()
    open_src_docs: Dict[str, fitz.Document] = {}

    candidate_labels: List[Dict[str, Any]] = []
    page_records: List[Dict[str, Any]] = []
    warnings: List[str] = []
    total_invoices_removed = 0
    total_pages_flagged = 0
    total_pages_processed = 0
    inspect_ms = 0.0
    crop_ms = 0.0

    try:
        for sl in slices:
            src_path = sl["src_path"]
            filename = sl["filename"]
            pno_start = int(sl["pno_start"])
            pno_end = int(sl["pno_end"])

            src_doc = open_src_docs.get(src_path)
            if src_doc is None:
                try:
                    src_doc = fitz.open(src_path)
                    if src_doc.is_encrypted:
                        warnings.append(f"File '{filename}' skipped: Password-protected PDF documents are not supported.")
                        src_doc.close()
                        continue
                    if len(src_doc) == 0:
                        warnings.append(f"File '{filename}' skipped: PDF document contains zero pages.")
                        src_doc.close()
                        continue
                    open_src_docs[src_path] = src_doc
                except Exception as exc:
                    warnings.append(f"Corrupted or unreadable PDF '{filename}' skipped: {str(exc)}")
                    continue

            doc_len = len(src_doc)
            safe_end = min(pno_end, doc_len)

            for pno in range(pno_start, safe_end):
                total_pages_processed += 1
                t0_insp = time.perf_counter()

                src_page = src_doc[pno]
                inspection = pdf_inspector.inspect_page(src_page, pno)

                courier, confidence = courier_sorter_service.detect_courier(
                    text=inspection.full_text,
                    header_text=inspection.top_half_text,
                    marketplace=getattr(inspection, "marketplace", None),
                )
                wbl_id = extract_waybill_id(inspection.full_text, courier)
                sku_items, order_id = picklist_generator_service.extract_skus(
                    inspection.full_text,
                    known_wbl_id=wbl_id,
                )

                # Fallback check across upper/label half text if Order/WBL/SKU still missing on tight crop
                geom_sku = getattr(inspection, "extracted_sku", None)
                if not order_id or not wbl_id or (not sku_items and not geom_sku):
                    raw_full_text = src_page.get_text("text") or ""
                    if raw_full_text:
                        if not wbl_id:
                            wbl_id = extract_waybill_id(raw_full_text, courier)
                        if not order_id or (not sku_items and not geom_sku):
                            label_half_lines = []
                            for ln in raw_full_text.splitlines():
                                if re.search(r"\b(tax\s*invoice|gstin|original\s*for\s*recipient|taxable\s*value)\b", ln, re.I):
                                    break
                                label_half_lines.append(ln)
                            label_half_text = "\n".join(label_half_lines) if label_half_lines else raw_full_text[:1500]
                            fb_skus, fallback_ord = picklist_generator_service.extract_skus(
                                label_half_text,
                                known_wbl_id=wbl_id,
                            )
                            if not order_id and fallback_ord:
                                order_id = fallback_ord
                            if not sku_items and fb_skus:
                                sku_items = fb_skus

                if order_id:
                    order_id = re.sub(r"\s+", "", order_id).strip().upper()
                if wbl_id:
                    wbl_id = re.sub(r"\s+", "", wbl_id).strip().upper()

                mp = getattr(inspection, "marketplace", None)
                if geom_sku and (
                    not sku_items
                    or mp == "Snapdeal"
                    or (mp == "Flipkart" and len(sku_items) <= 1)
                    or (len(sku_items) == 1 and len(geom_sku) >= len(sku_items[0].sku))
                ):
                    sku_dicts = [{
                        "sku": geom_sku,
                        "quantity": getattr(inspection, "extracted_qty", 1) or (sku_items[0].quantity if sku_items else 1),
                        "order_id": order_id,
                    }]
                else:
                    sku_dicts = [
                        {
                            "sku": s.sku,
                            "quantity": s.quantity,
                            "description": s.description,
                            "order_id": s.order_id or order_id,
                            "match_type": s.match_type,
                            "confidence": s.confidence,
                        }
                        for s in sku_items
                    ]

                raw_sku = sku_dicts[0]["sku"] if sku_dicts else "UNMATCHED"

                is_label_extracted = False
                is_invoice_removed = False
                is_flagged = inspection.is_flagged_for_review
                review_reason = inspection.review_reason
                crop_box: Optional[fitz.Rect] = None

                can_remove_invoice, safety_reason = invoice_detector_service.can_safely_remove_invoice(inspection)

                if inspection.layout_type == "tax_invoice":
                    if remove_invoice:
                        is_invoice_removed = True
                        total_invoices_removed += 1
                    else:
                        warnings.append(f"[{filename} p.{pno+1}] Standalone invoice page retained as requested.")
                elif inspection.layout_type == "split_label_invoice":
                    if remove_invoice and can_remove_invoice:
                        is_label_extracted = True
                        is_invoice_removed = True
                        total_invoices_removed += 1
                        crop_box = inspection.label_rect or fitz.Rect(0, 0, inspection.width, inspection.height * 0.52)
                    else:
                        is_label_extracted = True
                        is_flagged = True
                        total_pages_flagged += 1
                        review_reason = safety_reason or "Split layout invoice could not be safely isolated."
                        warnings.append(f"[{filename} p.{pno+1}] Preserved full page: {review_reason}")
                        crop_box = fitz.Rect(0, 0, inspection.width, inspection.height)
                else:
                    is_label_extracted = True
                    if inspection.is_flagged_for_review or not inspection.label_rect:
                        total_pages_flagged += 1
                        warnings.append(f"[{filename} p.{pno+1}] Ambiguous page layout: {inspection.review_reason}")
                        crop_box = fitz.Rect(0, 0, inspection.width, inspection.height)
                    else:
                        crop_box = inspection.label_rect

                inspect_ms += (time.perf_counter() - t0_insp) * 1000.0

                if is_label_extracted and crop_box is not None:
                    t0_crop = time.perf_counter()
                    chunk_page_idx = len(worker_doc)
                    pdf_cropper_service.place_label_on_thermal_page(
                        src_doc=src_doc,
                        src_page_num=pno,
                        crop_box=crop_box,
                        target_doc=worker_doc,
                        tight_crop=tight_crop,
                        fixed_4x6=fixed_4x6,
                    )
                    crop_ms += (time.perf_counter() - t0_crop) * 1000.0

                    candidate_labels.append({
                        "filename": filename,
                        "src_path": src_path,
                        "pno": pno,
                        "crop_box": [crop_box.x0, crop_box.y0, crop_box.x1, crop_box.y1],
                        "chunk_pdf_path": chunk_pdf_path,
                        "chunk_page_index": chunk_page_idx,
                        "courier_partner": courier,
                        "wbl_id": wbl_id,
                        "order_id": order_id,
                        "raw_sku": raw_sku,
                        "sku_items": sku_dicts,
                        "is_flagged": is_flagged,
                        "review_reason": review_reason,
                        "seq_key": (int(sl.get("file_index", 0)), pno),
                        "raw_text": (inspection.full_text or "")[:2000],
                        "marketplace": getattr(inspection, "marketplace", "Meesho") or "Meesho",
                    })

                page_records.append({
                    "input_filename": filename,
                    "page_number": pno + 1,
                    "page_type": inspection.layout_type,
                    "is_label_extracted": is_label_extracted,
                    "is_invoice_removed": is_invoice_removed,
                    "is_flagged_for_review": is_flagged,
                    "review_reason": review_reason,
                    "courier_partner": courier,
                    "courier_confidence": confidence,
                    "sku_items": sku_dicts,
                    "marketplace": getattr(inspection, "marketplace", "Meesho") or "Meesho",
                    "dimensions_pt": [
                        round(crop_box.width + (0.0 if tight_crop else 20.0), 1) if crop_box else round(inspection.width, 1),
                        round(crop_box.height + (0.0 if tight_crop else 20.0), 1) if crop_box else round(inspection.height, 1),
                    ],
                })

        # Persist independent worker cropped PDF if it extracted at least 1 label
        if len(worker_doc) > 0:
            Path(chunk_pdf_path).parent.mkdir(parents=True, exist_ok=True)
            worker_doc.save(chunk_pdf_path, garbage=0, deflate=False)
        else:
            chunk_pdf_path = ""

        return {
            "chunk_id": chunk_id,
            "chunk_pdf_path": chunk_pdf_path,
            "candidate_labels": candidate_labels,
            "page_records": page_records,
            "warnings": warnings,
            "total_invoices_removed": total_invoices_removed,
            "total_pages_flagged": total_pages_flagged,
            "total_pages_processed": total_pages_processed,
            "inspect_ms": round(inspect_ms, 2),
            "crop_ms": round(crop_ms, 2),
        }
    finally:
        try:
            worker_doc.close()
        except Exception:
            pass
        for d in open_src_docs.values():
            try:
                d.close()
            except Exception:
                pass
