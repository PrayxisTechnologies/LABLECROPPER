"""LabelFlow high-performance parallel PDF processing orchestrator."""

import asyncio
import json
import os
import re
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from fastapi import UploadFile
import fitz  # PyMuPDF

from app.core.config import get_settings
from app.core.errors import PlatformMismatchException
from app.core.logging import logger
from app.db.mongodb import ObjectId, get_db
from app.schemas.decision import AmbiguousLabelItem
from app.schemas.processing import (
    CourierSummary,
    DownloadLinks,
    DuplicateLabelItem,
    ExtractedSKU,
    LabelOutputFormat,
    MarketplaceSummary,
    PageProcessingRecord,
    PicklistItem,
    ProcessingConfig,
    ProcessingJobResponse,
    SortCriterion,
)
from app.services.inventory.service import inventory_service
from app.services.master_sheet.service import master_sheet_service
from app.services.pdf.courier_sorter import courier_sorter_service
from app.services.pdf.cropper import pdf_cropper_service
from app.services.pdf.inspector import pdf_inspector
from app.services.pdf.job_tracker import job_progress_tracker
from app.services.pdf.waybill_extractor import detect_marketplace, extract_waybill_id
from app.services.pdf.worker_pool import (
    get_process_pool,
    process_pdf_chunk_worker,
    resolve_worker_count,
)
from app.services.picklist.generator import (
    COLOR_KEYWORDS,
    get_main_sku_group,
    is_valid_sku_candidate,
    picklist_generator_service,
)
from app.services.sku_intelligence.engine import SKUIntelligenceEngine

try:
    from pymongo import UpdateOne
except ImportError:
    UpdateOne = None  # type: ignore

PDF_MAGIC_BYTES = b"%PDF-"


def extract_smart_sku_candidates(raw_sku: str) -> Tuple[str, str, List[str]]:
    """Smart candidate keyword generator for unrecognized SKUs.

    Returns (default_sku_name, default_keyword, candidates_list).
    """
    clean_raw = raw_sku.strip()
    if not clean_raw or not is_valid_sku_candidate(clean_raw):
        return "UNKNOWN", "UNKNOWN", []

    upper_raw = clean_raw.upper()
    raw_tokens = [t.strip() for t in re.split(r"[\s_\-\/\.]+", clean_raw) if len(t.strip()) >= 2]
    word_tokens = [t for t in raw_tokens if not t.isdigit()]

    found_colors: List[str] = []
    for c in COLOR_KEYWORDS:
        if re.search(rf"\b{c}\b", upper_raw) or (c in upper_raw and len(c) >= 4):
            if c not in found_colors:
                found_colors.append(c)

    candidates: List[str] = []
    if word_tokens:
        first_w = word_tokens[0]
        first_w_upper = first_w.upper()
        is_first_color = any(
            c == first_w_upper or (len(c) >= 4 and c in first_w_upper)
            for c in COLOR_KEYWORDS
        )
        if not is_first_color:
            candidates.append(first_w)
            if len(word_tokens) >= 2:
                combo = f"{first_w} {word_tokens[1]}"
                if combo.upper() not in [c.upper() for c in candidates]:
                    candidates.append(combo)

    for fc in found_colors:
        if fc.upper() not in [c.upper() for c in candidates]:
            candidates.append(fc)

    for wt in word_tokens:
        if wt.upper() not in [c.upper() for c in candidates]:
            candidates.append(wt)

    if len(word_tokens) >= 2:
        combo = " ".join(word_tokens[:2])
        if combo.upper() not in [c.upper() for c in candidates]:
            candidates.append(combo)

    if clean_raw.upper() not in [c.upper() for c in candidates]:
        candidates.append(clean_raw)

    default_sku = candidates[0] if candidates else clean_raw
    default_keyword = candidates[0] if candidates else clean_raw
    return default_sku, default_keyword, candidates


def _sanitize_filename(name: str, fallback: str) -> str:
    """Keep clean safe filename without path traversal components."""
    base = Path(name or fallback).name
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base).strip()
    return cleaned or fallback


def _validate_and_write_pdf_to_disk(
    filename: str,
    raw_bytes: bytes,
    disk_path: Path,
    max_upload_bytes: int,
) -> Tuple[bool, int, List[str]]:
    """Single-pass validation (extension, size, magic header, page count) + disk write."""
    errors: List[str] = []
    size_bytes = len(raw_bytes)
    if not filename.lower().endswith(".pdf"):
        errors.append(f"Invalid file extension. Expected '.pdf', received '{filename}'.")
    if size_bytes == 0:
        errors.append("File is empty (0 bytes).")
    elif max_upload_bytes > 0 and size_bytes > max_upload_bytes:
        errors.append(f"File size exceeds limit ({size_bytes / (1024 * 1024):.2f} MB).")
    elif PDF_MAGIC_BYTES not in raw_bytes[:1024]:
        errors.append("Missing valid PDF header signature (%PDF-). File may be corrupted or disguised.")

    if errors:
        return False, 0, errors

    try:
        with open(disk_path, "wb") as f_out:
            f_out.write(raw_bytes)
        doc = fitz.open(str(disk_path))
        try:
            if doc.is_encrypted:
                return False, 0, ["Password-protected PDF documents are not supported."]
            page_count = len(doc)
            if page_count == 0:
                return False, 0, ["PDF document contains zero pages."]
            return True, page_count, []
        finally:
            doc.close()
    except Exception as exc:
        return False, 0, [f"Corrupted or invalid PDF document: {str(exc)}"]


class PDFBatchProcessor:
    """Orchestrates parallel multi-process PDF processing with live SSE telemetry."""

    def __init__(self) -> None:
        self.settings = get_settings()

    async def stage_uploaded_files(
        self,
        files: List[UploadFile],
        job_id: Optional[str] = None,
    ) -> Tuple[str, Path, List[Dict[str, Any]], List[str], int, float]:
        """Read uploaded PDFs once, validate cleanly, persist source files to job_dir.

        Returns (job_id, job_dir, valid_file_specs, warnings, total_input_pages, stage_ms).
        """
        t0 = time.perf_counter()
        jid = job_id or f"job_{uuid.uuid4().hex[:12]}"
        base_storage = Path(self.settings.STORAGE_DIR)
        job_dir = base_storage / "jobs" / jid
        job_dir.mkdir(parents=True, exist_ok=True)

        job_progress_tracker.init_job(jid, total_pages=0, stage="Validating")
        job_progress_tracker.update(jid, stage="Validating", percent=5.0)

        warnings: List[str] = []
        valid_file_specs: List[Dict[str, Any]] = []
        total_input_pages = 0
        max_bytes = self.settings.max_upload_bytes if self.settings.MAX_UPLOAD_SIZE_MB > 0 else 0

        async def _read_and_prepare(f_idx: int, uf: UploadFile) -> Tuple[int, str, Optional[Path], int, List[str]]:
            orig_name = _sanitize_filename(uf.filename or f"upload_{f_idx+1}.pdf", f"upload_{f_idx+1}.pdf")
            raw_bytes = await uf.read()
            disk_path = job_dir / f"src_{f_idx}_{orig_name}"
            ok, page_count, errs = await asyncio.to_thread(
                _validate_and_write_pdf_to_disk,
                orig_name,
                raw_bytes,
                disk_path,
                max_bytes,
            )
            return f_idx, orig_name, (disk_path if ok else None), page_count, errs

        prep_results = await asyncio.gather(*(_read_and_prepare(idx, f) for idx, f in enumerate(files)))
        for f_idx, fname, disk_path, page_count, errs in prep_results:
            if disk_path is None:
                warnings.append(f"File '{fname}' skipped: {', '.join(errs)}")
                continue
            total_input_pages += page_count
            valid_file_specs.append({
                "file_index": f_idx,
                "filename": fname,
                "src_path": str(disk_path),
                "page_count": page_count,
            })

        stage_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        job_progress_tracker.update(
            jid,
            stage="Inspecting",
            total_pages=total_input_pages,
            percent=15.0,
            metrics={"upload_validate_ms": stage_ms},
        )
        return jid, job_dir, valid_file_specs, warnings, total_input_pages, stage_ms

    @staticmethod
    def _build_worker_chunks(
        valid_file_specs: List[Dict[str, Any]],
        tmp_workers_dir: Path,
        chunk_size: int,
        remove_invoice: bool,
        tight_crop: bool,
        fixed_4x6: bool,
    ) -> List[Dict[str, Any]]:
        """Pack pages from single or multiple PDFs into balanced worker chunks."""
        tasks: List[Dict[str, Any]] = []
        cur_slices: List[Dict[str, Any]] = []
        cur_pages = 0

        def _flush_chunk():
            nonlocal cur_slices, cur_pages
            if not cur_slices:
                return
            cid = len(tasks)
            tasks.append({
                "chunk_id": cid,
                "slices": cur_slices,
                "chunk_pdf_path": str(tmp_workers_dir / f"chunk_{cid}.pdf"),
                "remove_invoice": remove_invoice,
                "tight_crop": tight_crop,
                "fixed_4x6": fixed_4x6,
            })
            cur_slices = []
            cur_pages = 0

        for spec in valid_file_specs:
            total_p = int(spec["page_count"])
            p = 0
            while p < total_p:
                room = max(1, chunk_size - cur_pages)
                take = min(room, total_p - p)
                cur_slices.append({
                    "file_index": spec["file_index"],
                    "filename": spec["filename"],
                    "src_path": spec["src_path"],
                    "pno_start": p,
                    "pno_end": p + take,
                })
                cur_pages += take
                p += take
                if cur_pages >= chunk_size:
                    _flush_chunk()
        _flush_chunk()
        return tasks

    async def process_batch(
        self,
        files: List[UploadFile],
        config: ProcessingConfig,
        user_skus: Optional[List[Dict[str, Any]]] = None,
        user_decisions: Optional[List[Dict[str, Any]]] = None,
        user_id: Optional[str] = None,
        marketplace: Optional[str] = None,
        recent_job_ids: Optional[List[str]] = None,
        job_id: Optional[str] = None,
        use_parallel: bool = True,
    ) -> ProcessingJobResponse:
        """Validate, inspect, crop, sort, deduplicate, and assemble batch from UploadFiles."""
        jid, job_dir, valid_file_specs, init_warnings, total_input_pages, upload_ms = await self.stage_uploaded_files(
            files=files,
            job_id=job_id,
        )
        orig_filenames = [f.filename for f in files if f.filename]
        return await self.process_staged_batch(
            job_id=jid,
            job_dir=job_dir,
            valid_file_specs=valid_file_specs,
            init_warnings=init_warnings,
            total_input_pages=total_input_pages,
            total_uploaded_files=len(files),
            original_filenames=orig_filenames,
            config=config,
            user_skus=user_skus,
            user_decisions=user_decisions,
            user_id=user_id,
            marketplace=marketplace,
            upload_validate_ms=upload_ms,
            use_parallel=use_parallel,
        )

    async def process_staged_batch(
        self,
        job_id: str,
        job_dir: Path,
        valid_file_specs: List[Dict[str, Any]],
        init_warnings: List[str],
        total_input_pages: int,
        total_uploaded_files: int,
        original_filenames: List[str],
        config: ProcessingConfig,
        user_skus: Optional[List[Dict[str, Any]]] = None,
        user_decisions: Optional[List[Dict[str, Any]]] = None,
        user_id: Optional[str] = None,
        marketplace: Optional[str] = None,
        upload_validate_ms: float = 0.0,
        use_parallel: bool = True,
    ) -> ProcessingJobResponse:
        """Execute high-speed parallel chunk processing on pre-staged source PDFs."""
        t_total_start = time.perf_counter()
        created_at = datetime.now(timezone.utc)
        db = get_db()
        api_prefix = self.settings.API_V1_PREFIX

        sku_engine: Optional[SKUIntelligenceEngine] = None
        if user_skus or user_decisions:
            sku_engine = SKUIntelligenceEngine(
                user_skus=user_skus or [],
                user_decisions=user_decisions,
            )

        tmp_workers_dir = job_dir / "_tmp_workers"
        tmp_workers_dir.mkdir(parents=True, exist_ok=True)

        tight_crop = config.output_format == LabelOutputFormat.TIGHT_CROP
        fixed_4x6 = False  # Preserves verified thermal label bounds cleanly unless explicitly requested

        chunk_size = max(4, int(getattr(self.settings, "PDF_CHUNK_PAGES", 24) or 24))
        worker_count = resolve_worker_count(total_input_pages, len(valid_file_specs)) if use_parallel else 1
        worker_timeout = max(15, int(getattr(self.settings, "PDF_WORKER_TIMEOUT_SEC", 120) or 120))

        chunk_tasks = self._build_worker_chunks(
            valid_file_specs=valid_file_specs,
            tmp_workers_dir=tmp_workers_dir,
            chunk_size=chunk_size,
            remove_invoice=bool(config.remove_invoice),
            tight_crop=tight_crop,
            fixed_4x6=fixed_4x6,
        )

        logger.info(
            "Job %s staged: %d files (%d pages) -> %d chunk(s), workers=%d (parallel=%s)",
            job_id,
            total_uploaded_files,
            total_input_pages,
            len(chunk_tasks),
            worker_count,
            use_parallel and worker_count > 1,
        )

        job_progress_tracker.update(
            job_id,
            stage="Inspecting",
            total_pages=total_input_pages,
            processed_pages=0,
            percent=16.0,
        )

        warnings: List[str] = list(init_warnings)
        chunk_results: List[Dict[str, Any]] = []
        processed_pages_so_far = 0
        preview_published = False

        try:
            t_worker_start = time.perf_counter()
            pool = get_process_pool(worker_count) if (use_parallel and worker_count > 1 and len(chunk_tasks) > 1) else None

            if pool is not None:
                loop = asyncio.get_running_loop()
                in_flight_sem = asyncio.Semaphore(max(worker_count * 2, 4))

                async def _run_chunk_with_recovery(task_item: Dict[str, Any]) -> Dict[str, Any]:
                    async with in_flight_sem:
                        try:
                            fut = loop.run_in_executor(pool, process_pdf_chunk_worker, task_item)
                            return await asyncio.wait_for(fut, timeout=worker_timeout)
                        except Exception as w_err:
                            logger.warning(
                                "Worker chunk %d failed/timed out for job %s (%s); recovering in-process.",
                                task_item["chunk_id"],
                                job_id,
                                str(w_err),
                            )
                            return await asyncio.to_thread(process_pdf_chunk_worker, task_item)

                pending = [asyncio.create_task(_run_chunk_with_recovery(t)) for t in chunk_tasks]
                for coro in asyncio.as_completed(pending):
                    res = await coro
                    chunk_results.append(res)
                    processed_pages_so_far += int(res.get("total_pages_processed", 0))
                    pct = 16.0 + (54.0 * processed_pages_so_far / max(1, total_input_pages))

                    # Make progressive preview available as soon as first chunk with labels completes
                    if not preview_published and res.get("chunk_pdf_path") and Path(res["chunk_pdf_path"]).exists():
                        preview_pdf = job_dir / "preview_chunk.pdf"
                        try:
                            shutil.copyfile(res["chunk_pdf_path"], preview_pdf)
                            preview_published = True
                        except Exception:
                            pass

                    job_progress_tracker.update(
                        job_id,
                        stage="Cropping",
                        processed_pages=processed_pages_so_far,
                        total_pages=total_input_pages,
                        percent=pct,
                        preview_ready=preview_published,
                        preview_url=(f"{api_prefix}/labels/jobs/{job_id}/preview/partial" if preview_published else None),
                    )
            else:
                for t_item in chunk_tasks:
                    res = await asyncio.to_thread(process_pdf_chunk_worker, t_item)
                    chunk_results.append(res)
                    processed_pages_so_far += int(res.get("total_pages_processed", 0))
                    pct = 16.0 + (54.0 * processed_pages_so_far / max(1, total_input_pages))
                    if not preview_published and res.get("chunk_pdf_path") and Path(res["chunk_pdf_path"]).exists():
                        preview_pdf = job_dir / "preview_chunk.pdf"
                        try:
                            shutil.copyfile(res["chunk_pdf_path"], preview_pdf)
                            preview_published = True
                        except Exception:
                            pass
                    job_progress_tracker.update(
                        job_id,
                        stage="Cropping",
                        processed_pages=processed_pages_so_far,
                        total_pages=total_input_pages,
                        percent=pct,
                        preview_ready=preview_published,
                        preview_url=(f"{api_prefix}/labels/jobs/{job_id}/preview/partial" if preview_published else None),
                    )

            worker_wall_ms = round((time.perf_counter() - t_worker_start) * 1000.0, 2)
            total_inspect_ms = round(sum(float(r.get("inspect_ms", 0.0)) for r in chunk_results), 2)
            total_crop_ms = round(sum(float(r.get("crop_ms", 0.0)) for r in chunk_results), 2)

            # Reassemble chunk metadata deterministically in original chunk sequence
            chunk_results.sort(key=lambda r: int(r.get("chunk_id", 0)))

            candidate_labels: List[Dict[str, Any]] = []
            page_records: List[PageProcessingRecord] = []
            ambiguous_labels: List[AmbiguousLabelItem] = []
            seen_ambiguous_signatures: Set[str] = set()
            total_invoices_removed = 0
            total_pages_flagged = 0
            sku_match_cache: Dict[str, Tuple[Optional[str], str, float, bool, List[str]]] = {}
            sku_main_cache: Dict[str, str] = {}

            for cr in chunk_results:
                warnings.extend(cr.get("warnings") or [])
                total_invoices_removed += int(cr.get("total_invoices_removed", 0))
                total_pages_flagged += int(cr.get("total_pages_flagged", 0))

                for pr_dict in cr.get("page_records") or []:
                    pr_skus = [ExtractedSKU(**s) for s in (pr_dict.get("sku_items") or [])]
                    page_records.append(
                        PageProcessingRecord(
                            input_filename=pr_dict["input_filename"],
                            page_number=pr_dict["page_number"],
                            page_type=pr_dict["page_type"],
                            is_label_extracted=pr_dict["is_label_extracted"],
                            is_invoice_removed=pr_dict["is_invoice_removed"],
                            is_flagged_for_review=pr_dict["is_flagged_for_review"],
                            review_reason=pr_dict.get("review_reason"),
                            courier_partner=pr_dict["courier_partner"],
                            courier_confidence=pr_dict["courier_confidence"],
                            sku_items=pr_skus,
                            marketplace=pr_dict.get("marketplace", "Meesho"),
                            dimensions_pt=pr_dict.get("dimensions_pt", []),
                        )
                    )

                for lbl in cr.get("candidate_labels") or []:
                    raw_sku = lbl.get("raw_sku") or "UNMATCHED"
                    order_id = lbl.get("order_id")
                    sku_items = [ExtractedSKU(**s) for s in (lbl.get("sku_items") or [])]

                    is_ambiguous = False
                    candidates: List[str] = []
                    matched_sku: Optional[str] = None
                    matched_kw: Optional[str] = None

                    if sku_engine:
                        if len(sku_items) > 1:
                            resolved_multi: List[ExtractedSKU] = []
                            for orig_item in sku_items:
                                item_raw = orig_item.sku
                                m_sku, m_type, m_conf, _, _ = sku_engine.match_label_text(
                                    lbl.get("raw_text", ""),
                                    candidate_sku=item_raw if item_raw != "UNMATCHED" else None,
                                )
                                if m_sku:
                                    resolved_multi.append(
                                        ExtractedSKU(
                                            sku=item_raw if item_raw != "UNMATCHED" else m_sku,
                                            quantity=orig_item.quantity,
                                            description=m_sku,
                                            order_id=order_id,
                                            match_type=m_type,
                                            confidence=m_conf,
                                        )
                                    )
                                else:
                                    resolved_multi.append(
                                        ExtractedSKU(
                                            sku=item_raw,
                                            quantity=orig_item.quantity,
                                            description="UNKNOWN",
                                            order_id=order_id,
                                            match_type="unrecognized",
                                            confidence=0.0,
                                        )
                                    )
                            sku_items = resolved_multi
                        else:
                            cache_key = raw_sku if raw_sku != "UNMATCHED" else (lbl.get("raw_text") or "")[:300]
                            if cache_key in sku_match_cache:
                                matched_sku, match_type, conf, is_ambiguous, candidates = sku_match_cache[cache_key]
                            else:
                                matched_sku, match_type, conf, is_ambiguous, candidates = sku_engine.match_label_text(
                                    lbl.get("raw_text", ""),
                                    candidate_sku=raw_sku if raw_sku != "UNMATCHED" else None,
                                )
                                sku_match_cache[cache_key] = (matched_sku, match_type, conf, is_ambiguous, candidates)

                            if matched_sku:
                                sku_items = [
                                    ExtractedSKU(
                                        sku=raw_sku if raw_sku != "UNMATCHED" else matched_sku,
                                        quantity=sku_items[0].quantity if sku_items else 1,
                                        description=matched_sku,
                                        order_id=order_id,
                                        match_type=match_type,
                                        confidence=conf,
                                    )
                                ]
                            elif sku_items:
                                default_sku, default_kw, candidates = extract_smart_sku_candidates(sku_items[0].sku)
                                is_ambiguous = True
                                matched_sku = "UNKNOWN"
                                matched_kw = default_kw
                                sku_items = [
                                    ExtractedSKU(
                                        sku=raw_sku,
                                        quantity=sku_items[0].quantity,
                                        description="UNKNOWN",
                                        order_id=order_id,
                                        match_type="unrecognized",
                                        confidence=0.0,
                                    )
                                ]
                    elif user_id and sku_items and raw_sku != "UNMATCHED":
                        default_sku, default_kw, candidates = extract_smart_sku_candidates(sku_items[0].sku)
                        is_ambiguous = True
                        matched_sku = default_sku
                        matched_kw = default_kw

                    lbl_idx = len(candidate_labels)
                    lbl["original_index"] = lbl_idx
                    lbl["sku_items"] = sku_items
                    lbl["crop_box_list"] = lbl["crop_box"]
                    lbl["crop_box"] = fitz.Rect(*lbl["crop_box"])
                    candidate_labels.append(lbl)

                    if is_ambiguous and candidates:
                        raw_sku_val = sku_items[0].sku if sku_items else (raw_sku if raw_sku != "UNMATCHED" else "")
                        suggested_kw = matched_kw or candidates[0]
                        suggested_sku = matched_sku or candidates[0]
                        sig = (suggested_kw or suggested_sku or raw_sku_val).strip().upper()
                        if sig and sig not in seen_ambiguous_signatures:
                            seen_ambiguous_signatures.add(sig)
                            ambiguous_labels.append(
                                AmbiguousLabelItem(
                                    label_index=lbl_idx,
                                    filename=lbl["filename"],
                                    page_number=int(lbl["pno"]) + 1,
                                    raw_text_snippet=raw_sku_val or candidates[0],
                                    original_sku=raw_sku_val or candidates[0],
                                    detected_candidates=candidates,
                                    chosen_sku=suggested_sku,
                                    matching_keyword=suggested_kw,
                                )
                            )

            # Enforce platform match when uploaded from a dedicated marketplace cropper page
            if marketplace and candidate_labels:
                def _canonical_mp(val: Optional[str]) -> str:
                    c_val = (val or "").strip().lower()
                    if c_val in ("flipkart", "shopsy"):
                        return "Flipkart"
                    if c_val == "snapdeal":
                        return "Snapdeal"
                    if c_val == "amazon":
                        return "Amazon"
                    if c_val == "myntra":
                        return "Myntra"
                    if c_val == "meesho":
                        return "Meesho"
                    return (val or "Unknown").strip().capitalize()

                expected_mp = _canonical_mp(marketplace)
                mismatched_mps = sorted({
                    _canonical_mp(c.get("marketplace"))
                    for c in candidate_labels
                    if _canonical_mp(c.get("marketplace")) != expected_mp
                })
                if mismatched_mps:
                    shutil.rmtree(job_dir, ignore_errors=True)
                    raise PlatformMismatchException(
                        expected_platform=expected_mp,
                        detected_platforms=mismatched_mps,
                    )

            # 3b. Fast Bulk MongoDB Duplicate Detection (Zero disk JSON scanning!)
            t_dup_start = time.perf_counter()
            detected_duplicates: List[DuplicateLabelItem] = []
            seen_duplicate_keys: Set[str] = set()
            previous_orders_map: Dict[str, Dict[str, Any]] = {}

            batch_order_ids = {
                re.sub(r"\s+", "", c.get("order_id") or "").strip().upper()
                for c in candidate_labels
                if (c.get("order_id") or "").strip()
            }
            batch_wbl_ids = {
                re.sub(r"\s+", "", c.get("wbl_id") or "").strip().upper()
                for c in candidate_labels
                if (c.get("wbl_id") or "").strip()
            }

            if user_id and db is not None and (batch_order_ids or batch_wbl_ids):
                try:
                    user_clauses: List[Dict[str, Any]] = [{"user_id": str(user_id)}]
                    try:
                        if ObjectId.is_valid(str(user_id)):
                            user_clauses.append({"user_id": ObjectId(str(user_id))})
                    except Exception:
                        pass

                    or_queries: List[Dict[str, Any]] = []
                    if batch_order_ids:
                        ord_variants = set(batch_order_ids)
                        for o in batch_order_ids:
                            ord_variants.add(o.lower())
                        or_queries.append({"order_id": {"$in": list(ord_variants)}})
                    if batch_wbl_ids:
                        wbl_variants = set(batch_wbl_ids)
                        for w in batch_wbl_ids:
                            wbl_variants.add(w.lower())
                        or_queries.append({"wbl_id": {"$in": list(wbl_variants)}})

                    async def _bulk_dup_lookup() -> None:
                        # Query 1: Fast dedicated duplicate index
                        idx_filter = {
                            "$and": [
                                {"$or": user_clauses},
                                {"$or": or_queries},
                                {"is_trashed": {"$ne": True}},
                                {"is_printed": {"$ne": False}},
                            ]
                        }
                        if hasattr(db, "label_duplicate_index"):
                            cur_idx = db.label_duplicate_index.find(
                                idx_filter,
                                projection={
                                    "order_id": 1,
                                    "wbl_id": 1,
                                    "sku": 1,
                                    "courier": 1,
                                    "job_id": 1,
                                    "pdf_filename": 1,
                                    "printed_at": 1,
                                    "created_at": 1,
                                },
                            ).limit(5000)
                            async for d_doc in cur_idx:
                                ord_id = re.sub(r"\s+", "", d_doc.get("order_id") or "").strip().upper()
                                w_id = re.sub(r"\s+", "", d_doc.get("wbl_id") or "").strip().upper()
                                if not ord_id and not w_id:
                                    continue
                                info = {
                                    "order_id": d_doc.get("order_id"),
                                    "wbl_id": d_doc.get("wbl_id"),
                                    "sku": d_doc.get("sku") or "UNMATCHED",
                                    "courier": d_doc.get("courier") or "Unassigned",
                                    "previous_job_id": d_doc.get("job_id"),
                                    "previous_filename": d_doc.get("pdf_filename"),
                                    "previous_processed_at": d_doc.get("printed_at") or d_doc.get("created_at"),
                                }
                                if ord_id:
                                    previous_orders_map[ord_id] = info
                                if w_id:
                                    previous_orders_map[w_id] = info

                        # Query 2: Authoritative Master Sheet fallback (catches legacy batches not in duplicate index)
                        cur_ms = db.master_labels.find(
                            idx_filter,
                            projection={
                                "order_id": 1,
                                "wbl_id": 1,
                                "sku": 1,
                                "courier_partner": 1,
                                "appearances": 1,
                                "last_processed_at": 1,
                                "printed_at": 1,
                            },
                        ).limit(5000)
                        async for m_doc in cur_ms:
                            apps = [
                                a for a in m_doc.get("appearances", [])
                                if not a.get("is_trashed") and a.get("is_printed") is not False
                            ]
                            if not apps:
                                continue
                            prev_app = apps[-1]
                            ord_id = re.sub(r"\s+", "", m_doc.get("order_id") or "").strip().upper()
                            w_id = re.sub(r"\s+", "", m_doc.get("wbl_id") or "").strip().upper()
                            if not ord_id and not w_id:
                                continue
                            info = {
                                "order_id": m_doc.get("order_id"),
                                "wbl_id": m_doc.get("wbl_id"),
                                "sku": m_doc.get("sku") or "UNMATCHED",
                                "courier": m_doc.get("courier_partner") or "Unassigned",
                                "previous_job_id": prev_app.get("job_id"),
                                "previous_filename": prev_app.get("pdf_filename") or prev_app.get("input_filename"),
                                "previous_processed_at": m_doc.get("printed_at") or prev_app.get("printed_at") or m_doc.get("last_processed_at") or prev_app.get("created_at"),
                            }
                            if ord_id and ord_id not in previous_orders_map:
                                previous_orders_map[ord_id] = info
                            if w_id and w_id not in previous_orders_map:
                                previous_orders_map[w_id] = info

                    await asyncio.wait_for(_bulk_dup_lookup(), timeout=3.0)
                except Exception as e_dup:
                    logger.warning("Duplicate lookup timeout/notice for job %s: %s", job_id, str(e_dup))

            for c in candidate_labels:
                clean_ord = (c.get("order_id") or "").strip().upper()
                clean_wbl = (c.get("wbl_id") or "").strip().upper()
                if not clean_ord and not clean_wbl:
                    continue
                dup_info = (previous_orders_map.get(clean_ord) if clean_ord else None) or (
                    previous_orders_map.get(clean_wbl) if clean_wbl else None
                )
                if dup_info:
                    dup_key = f"{clean_ord}_{clean_wbl}_{c.get('filename')}_{c.get('pno')}"
                    if dup_key not in seen_duplicate_keys:
                        seen_duplicate_keys.add(dup_key)
                        detected_duplicates.append(
                            DuplicateLabelItem(
                                order_id=c.get("order_id") or dup_info.get("order_id") or f"AWB_{clean_wbl}",
                                wbl_id=clean_wbl or dup_info.get("wbl_id"),
                                sku=c.get("raw_sku") if c.get("raw_sku") != "UNMATCHED" else (dup_info.get("sku") or "UNMATCHED"),
                                courier=c.get("courier_partner") if c.get("courier_partner") != "Unassigned" else (dup_info.get("courier") or "Unassigned"),
                                input_filename=c.get("filename"),
                                page_number=c.get("pno", 0) + 1,
                                previous_job_id=dup_info.get("previous_job_id"),
                                previous_filename=dup_info.get("previous_filename"),
                                previous_processed_at=dup_info.get("previous_processed_at"),
                            )
                        )

            dup_ms = round((time.perf_counter() - t_dup_start) * 1000.0, 2)

            # 4. Filter candidate labels based on exclusions
            job_progress_tracker.update(job_id, stage="Sorting", percent=74.0)
            excluded_main_set = {s.strip().upper() for s in (config.excluded_main_skus or []) if s.strip()}
            excluded_sku_set = {s.strip().upper() for s in (config.excluded_skus or []) if s.strip()}
            excluded_courier_set = {s.strip().upper() for s in (config.excluded_couriers or []) if s.strip()}
            excluded_order_set = {str(s).strip().upper() for s in (config.excluded_order_ids or []) if str(s).strip()}
            excluded_mp_set = {s.strip().upper() for s in (config.excluded_marketplaces or []) if s.strip()}

            active_labels: List[Dict[str, Any]] = []
            for lbl in candidate_labels:
                lbl_mp = (lbl.get("marketplace") or "Meesho").strip().upper()
                if lbl_mp in excluded_mp_set:
                    continue

                lbl_ord = (lbl.get("order_id") or "").strip().upper()
                lbl_wbl = (lbl.get("wbl_id") or "").strip().upper()
                if (lbl_ord and lbl_ord in excluded_order_set) or (lbl_wbl and lbl_wbl in excluded_order_set):
                    continue

                courier_name = (lbl.get("courier_partner") or "Unassigned").strip().upper()
                if courier_name in excluded_courier_set:
                    continue

                sku_items = lbl.get("sku_items") or []
                if sku_items:
                    primary_sku = getattr(sku_items[0], "sku", str(sku_items[0])).strip()
                    parent_desc = getattr(sku_items[0], "description", None)
                    if parent_desc and str(parent_desc).strip() and str(parent_desc).strip().upper() not in ("UNMATCHED", "UNKNOWN", "UNKNOWN SKUS", "OTHER SKU", "OTHER"):
                        main_sku = str(parent_desc).strip().upper()
                    else:
                        clean_main_key = primary_sku.strip().upper()
                        if clean_main_key in sku_main_cache:
                            main_sku = sku_main_cache[clean_main_key]
                        else:
                            main_sku = get_main_sku_group(
                                primary_sku,
                                sku_engine=sku_engine,
                                user_skus=user_skus,
                                full_text=lbl.get("raw_text", ""),
                                smart_sku_detection=getattr(config, "smart_sku_detection", False),
                            ).strip().upper()
                            sku_main_cache[clean_main_key] = main_sku
                    lbl["main_sku"] = main_sku
                    if main_sku in excluded_main_set:
                        continue
                    if any(getattr(si, "sku", str(si)).strip().upper() in excluded_sku_set for si in sku_items):
                        continue
                else:
                    lbl["main_sku"] = "UNMATCHED"
                    if "UNMATCHED" in excluded_main_set or "UNMATCHED" in excluded_sku_set:
                        continue

                active_labels.append(lbl)

            if len(active_labels) < len(candidate_labels):
                warnings.append(
                    f"User filter applied: {len(candidate_labels) - len(active_labels)} label(s) excluded from output PDF."
                )

            total_labels_detected = len(candidate_labels)
            total_detected_duplicates = len(detected_duplicates)

            excluded_duplicates_count = 0
            unexcluded_duplicates: List[DuplicateLabelItem] = []
            for d in detected_duplicates:
                d_ord = (d.order_id or "").strip().upper()
                d_wbl = (d.wbl_id or "").strip().upper()
                if (d_ord and d_ord in excluded_order_set) or (d_wbl and d_wbl in excluded_order_set):
                    excluded_duplicates_count += 1
                else:
                    unexcluded_duplicates.append(d)

            has_duplicates = len(unexcluded_duplicates) > 0
            all_labels_duplicate = (
                total_labels_detected > 0
                and total_detected_duplicates == total_labels_detected
                and excluded_duplicates_count == 0
            )

            # 4b. Deterministic Sorting
            if config.sort_by == SortCriterion.COURIER:
                sorted_labels = courier_sorter_service.sort_by_courier(active_labels)
            elif config.sort_by == SortCriterion.SKU:
                sorted_labels = courier_sorter_service.sort_by_sku(active_labels)
            elif config.sort_by == SortCriterion.SKU_COURIER:
                sorted_labels = courier_sorter_service.sort_by_sku_and_courier(active_labels)
            elif config.sort_by == SortCriterion.MARKETPLACE:
                sorted_labels = courier_sorter_service.sort_by_marketplace(active_labels)
            elif config.sort_by == SortCriterion.MARKETPLACE_SKU_COURIER:
                sorted_labels = courier_sorter_service.sort_by_marketplace_sku_courier(active_labels)
            elif config.sort_by == SortCriterion.MARKETPLACE_COURIER:
                sorted_labels = courier_sorter_service.sort_by_marketplace_courier(active_labels)
            elif config.sort_by == SortCriterion.SKU_MARKETPLACE_COURIER:
                sorted_labels = courier_sorter_service.sort_by_sku_marketplace_courier(active_labels)
            elif config.sort_by == SortCriterion.COURIER_SKU_MARKETPLACE:
                sorted_labels = courier_sorter_service.sort_by_courier_sku_marketplace(active_labels)
            elif config.sort_by == SortCriterion.COURIER_MARKETPLACE_SKU:
                sorted_labels = courier_sorter_service.sort_by_courier_marketplace_sku(active_labels)
            elif config.sort_by == SortCriterion.SKU_COURIER_MARKETPLACE:
                sorted_labels = courier_sorter_service.sort_by_sku_courier_marketplace(active_labels)
            else:
                sorted_labels = sorted(active_labels, key=lambda x: x.get("original_index", 0))

            # 5. Fast C-Level PDF Assembly using insert_pdf() on pre-cropped worker PDFs
            job_progress_tracker.update(job_id, stage="Merging", percent=82.0)
            t_merge_start = time.perf_counter()

            ordered_refs: List[Tuple[str, int]] = []
            rec_map = {(pr.input_filename, pr.page_number): pr for pr in page_records}
            for idx, lbl in enumerate(sorted_labels):
                ordered_refs.append((lbl["chunk_pdf_path"], int(lbl["chunk_page_index"])))
                matched_rec = rec_map.get((lbl["filename"], int(lbl["pno"]) + 1))
                if matched_rec:
                    matched_rec.output_page_index = idx + 1
                lbl["output_page_index"] = idx + 1

            output_pdf_path = job_dir / "labels_thermal_4x6.pdf"
            generated_pages = await asyncio.to_thread(
                pdf_cropper_service.merge_cropped_pages,
                ordered_refs,
                output_pdf_path,
            )
            total_labels_generated = len(sorted_labels) if sorted_labels else 0
            if not sorted_labels and generated_pages == 1:
                warnings.append("No shipping labels were extracted from the uploaded document(s).")
            merge_ms = round((time.perf_counter() - t_merge_start) * 1000.0, 2)

            # 6. Generate Picklist CSV & Summaries
            job_progress_tracker.update(job_id, stage="Generating picklist", percent=92.0)
            should_generate_picklist = (
                config.enable_sku_picklist
                or config.sort_by in (SortCriterion.SKU, SortCriterion.SKU_COURIER)
            )
            picklist_items: List[PicklistItem] = []
            picklist_csv_path = job_dir / "sku_picklist.csv"
            if should_generate_picklist:
                picklist_items, csv_str = picklist_generator_service.build_picklist(sorted_labels)
                with open(picklist_csv_path, "w", encoding="utf-8") as f:
                    f.write(csv_str)

            courier_counts: Dict[str, int] = {}
            mp_counts: Dict[str, int] = {}
            for label in sorted_labels:
                c_name = label.get("courier_partner") or "Unassigned"
                courier_counts[c_name] = courier_counts.get(c_name, 0) + 1
                m_name = (label.get("marketplace") or "Meesho").capitalize()
                mp_counts[m_name] = mp_counts.get(m_name, 0) + 1

            denom = max(1, total_labels_generated)
            courier_breakdown = [
                CourierSummary(
                    courier=c_name,
                    label_count=cnt,
                    percentage=round((cnt / denom * 100), 1) if total_labels_generated > 0 else 0.0,
                )
                for c_name, cnt in sorted(courier_counts.items(), key=lambda x: -x[1])
            ]
            marketplace_breakdown = [
                MarketplaceSummary(
                    marketplace=m_name,
                    label_count=cnt,
                    percentage=round((cnt / denom * 100), 1) if total_labels_generated > 0 else 0.0,
                )
                for m_name, cnt in sorted(mp_counts.items(), key=lambda x: -x[1])
            ]

            raw_label_summary_items = [
                {
                    "courier": lbl.get("courier_partner") or "Unassigned",
                    "order_id": lbl.get("order_id"),
                    "sku_items": lbl.get("sku_items") or [],
                    "raw_text": lbl.get("raw_text", ""),
                    "output_page_index": lbl.get("output_page_index"),
                }
                for lbl in candidate_labels
            ]
            main_skus, all_skus = picklist_generator_service.group_skus_for_inspection(
                raw_label_summary_items,
                sku_engine=sku_engine,
                user_skus=user_skus,
                smart_sku_detection=getattr(config, "smart_sku_detection", False),
            )

            detected_mp = "Meesho"
            if sorted_labels:
                first_name = sorted_labels[0].get("filename") or ""
                detected_mp = detect_marketplace(first_name + " " + sorted_labels[0].get("raw_text", ""), first_name)

            clean_mp = (marketplace or detected_mp).capitalize()
            mp_slug = clean_mp.lower()

            seq_num = 1
            if db is not None:
                try:
                    q: Dict[str, Any] = {"marketplace": clean_mp}
                    if user_id:
                        q["user_id"] = user_id
                    cnt_docs = await asyncio.wait_for(db.processing_jobs.count_documents(q), timeout=0.4)
                    seq_num = cnt_docs + 1
                except Exception:
                    seq_num = 1

            formatted_pdf_name = f"{mp_slug}{seq_num}prayxis.pdf"
            try:
                (job_dir / "formatted_name.txt").write_text(formatted_pdf_name, encoding="utf-8")
            except Exception:
                pass

            downloads = DownloadLinks(
                thermal_pdf=f"{api_prefix}/labels/jobs/{job_id}/download/pdf",
                picklist_csv=f"{api_prefix}/labels/jobs/{job_id}/download/picklist" if should_generate_picklist else None,
                report_json=f"{api_prefix}/labels/jobs/{job_id}/download/report",
            )

            stock_deduction_summary = None
            if user_id and sorted_labels:
                try:
                    stock_deduction_summary = await asyncio.wait_for(
                        inventory_service.deduct_stock_for_batch(
                            user_id=user_id,
                            job_id=job_id,
                            labels=sorted_labels,
                            marketplace=clean_mp,
                        ),
                        timeout=1.5,
                    )
                except Exception as e_inv:
                    logger.warning("Stock deduction warning for job %s: %s", job_id, str(e_inv))

            total_ms = round((time.perf_counter() - t_total_start) * 1000.0, 2)
            stage_metrics = {
                "upload_validate_ms": upload_validate_ms,
                "workers_wall_ms": worker_wall_ms,
                "inspect_cpu_ms": total_inspect_ms,
                "crop_cpu_ms": total_crop_ms,
                "duplicate_lookup_ms": dup_ms,
                "merge_ms": merge_ms,
                "total_pipeline_ms": total_ms,
                "workers_used": worker_count,
                "chunks_used": len(chunk_tasks),
            }

            job_response = ProcessingJobResponse(
                job_id=job_id,
                status="completed" if total_pages_flagged == 0 else "partial",
                created_at=created_at,
                config=config,
                total_files=total_uploaded_files,
                total_input_pages=total_input_pages,
                total_labels_generated=total_labels_generated,
                total_invoices_removed=total_invoices_removed,
                total_pages_flagged=total_pages_flagged,
                courier_breakdown=courier_breakdown,
                marketplace_breakdown=marketplace_breakdown,
                main_skus=main_skus,
                all_skus=all_skus,
                picklist_items=picklist_items,
                pages=page_records,
                warnings=warnings,
                has_ambiguity=len(ambiguous_labels) > 0,
                ambiguous_labels=ambiguous_labels,
                has_duplicates=has_duplicates,
                all_labels_duplicate=all_labels_duplicate,
                duplicate_labels=unexcluded_duplicates,
                excluded_duplicates_count=excluded_duplicates_count,
                total_labels_detected=total_labels_detected,
                is_printed=False,
                printed_at=None,
                formatted_filename=formatted_pdf_name,
                marketplace=clean_mp,
                stock_deduction_summary=stock_deduction_summary,
                downloads=downloads,
            )

            # Write synchronous fast report artifact so GET /status works immediately upon Completed SSE event
            try:
                (job_dir / "processing_report.json").write_text(job_response.model_dump_json(), encoding="utf-8")
            except Exception as e_rep:
                logger.warning("Failed writing processing_report.json for %s: %s", job_id, str(e_rep))

            job_progress_tracker.update(
                job_id,
                stage="Completed",
                processed_pages=total_input_pages,
                total_pages=total_input_pages,
                percent=100.0,
                result_ready=True,
                metrics=stage_metrics,
                job_dir=job_dir,
            )

            # 10. Non-blocking Background Disk Candidate JSON & Bulk MongoDB Persistence
            asyncio.create_task(
                self._persist_job_artifacts_and_master_background(
                    job_dir=job_dir,
                    candidate_labels=candidate_labels,
                    user_id=user_id,
                    job_id=job_id,
                    clean_mp=clean_mp,
                    formatted_pdf_name=formatted_pdf_name,
                    job_status=job_response.status,
                    created_at=created_at,
                    total_files=total_uploaded_files,
                    total_labels_generated=total_labels_generated,
                    total_invoices_removed=total_invoices_removed,
                    courier_breakdown=courier_breakdown,
                    main_skus=main_skus,
                    downloads=downloads,
                    ambiguous_labels=ambiguous_labels,
                    sorted_labels=sorted_labels,
                    original_filenames=original_filenames,
                )
            )

            logger.info(
                "Job %s completed (%s): %d labels, total=%.1fms (workers=%.1fms, merge=%.1fms, dup=%.1fms)",
                job_id,
                f"{worker_count}w/{len(chunk_tasks)}c",
                total_labels_generated,
                total_ms,
                worker_wall_ms,
                merge_ms,
                dup_ms,
            )
            return job_response

        except Exception as exc:
            job_progress_tracker.update(
                job_id,
                stage="Failed",
                error=str(exc),
                job_dir=job_dir,
            )
            raise
        finally:
            # Always clean up worker chunk temporary directory
            try:
                shutil.rmtree(tmp_workers_dir, ignore_errors=True)
            except Exception:
                pass

    async def _persist_job_artifacts_and_master_background(
        self,
        job_dir: Path,
        candidate_labels: List[Dict[str, Any]],
        user_id: Optional[str],
        job_id: str,
        clean_mp: str,
        formatted_pdf_name: str,
        job_status: str,
        created_at: datetime,
        total_files: int,
        total_labels_generated: int,
        total_invoices_removed: int,
        courier_breakdown: List[Any],
        main_skus: List[Any],
        downloads: Any,
        ambiguous_labels: List[Any],
        sorted_labels: List[Dict[str, Any]],
        original_filenames: Optional[List[str]] = None,
    ) -> None:
        """Background persistence for candidate_labels.json, bulk duplicate index, processing_jobs, and Master Sheet."""
        t_db_start = time.perf_counter()
        try:
            candidate_labels_serializable = []
            for c in candidate_labels:
                crop = c["crop_box"]
                candidate_labels_serializable.append({
                    "filename": c["filename"],
                    "pno": c["pno"],
                    "crop_box": [crop.x0, crop.y0, crop.x1, crop.y1],
                    "courier_partner": c["courier_partner"],
                    "wbl_id": c.get("wbl_id"),
                    "order_id": c["order_id"],
                    "raw_sku": c.get("raw_sku"),
                    "sku_items": [
                        si.model_dump() if hasattr(si, "model_dump") else si
                        for si in c.get("sku_items", [])
                    ],
                    "original_index": c["original_index"],
                    "raw_text": c.get("raw_text", ""),
                    "marketplace": c.get("marketplace", "Meesho"),
                })
            with open(job_dir / "candidate_labels.json", "w", encoding="utf-8") as f:
                json.dump(candidate_labels_serializable, f)
        except Exception as e_rep:
            logger.warning("Background candidate write error for job %s: %s", job_id, str(e_rep))

        try:
            db = get_db()
            if db is not None and user_id:
                await db.processing_jobs.insert_one({
                    "job_id": job_id,
                    "user_id": user_id,
                    "marketplace": clean_mp,
                    "formatted_filename": formatted_pdf_name,
                    "status": job_status,
                    "created_at": created_at,
                    "total_files": total_files,
                    "total_labels_generated": total_labels_generated,
                    "total_invoices_removed": total_invoices_removed,
                    "courier_breakdown": [c.model_dump() if hasattr(c, "model_dump") else c for c in courier_breakdown],
                    "main_skus": [m.model_dump() if hasattr(m, "model_dump") else m for m in main_skus],
                    "downloads": downloads.model_dump() if hasattr(downloads, "model_dump") else downloads,
                    "has_ambiguity": len(ambiguous_labels) > 0,
                    "original_filenames": original_filenames or [],
                    "is_printed": False,
                    "printed_at": None,
                })

                # Bulk upsert into label_duplicate_index (never stores blank order/wbl)
                if hasattr(db, "label_duplicate_index"):
                    dup_ops = []
                    for c in candidate_labels:
                        ord_c = re.sub(r"\s+", "", c.get("order_id") or "").strip().upper()
                        wbl_c = re.sub(r"\s+", "", c.get("wbl_id") or "").strip().upper()
                        if not ord_c and not wbl_c:
                            continue
                        doc_body = {
                            "user_id": str(user_id),
                            "job_id": job_id,
                            "order_id": ord_c,
                            "wbl_id": wbl_c,
                            "sku": c.get("raw_sku") or "UNMATCHED",
                            "courier": c.get("courier_partner") or "Unassigned",
                            "pdf_filename": formatted_pdf_name,
                            "created_at": created_at,
                            "is_trashed": False,
                            "is_printed": False,
                        }
                        if UpdateOne is not None and hasattr(db.label_duplicate_index, "bulk_write"):
                            dup_ops.append(
                                UpdateOne(
                                    {"user_id": str(user_id), "order_id": ord_c, "wbl_id": wbl_c, "job_id": job_id},
                                    {"$set": doc_body},
                                    upsert=True,
                                )
                            )
                    if dup_ops:
                        try:
                            await db.label_duplicate_index.bulk_write(dup_ops, ordered=False)
                        except Exception as e_bdup:
                            logger.warning("Duplicate index bulk_write notice: %s", str(e_bdup))

                # Bulk update user_skus keywords
                from app.api.v1.endpoints.skus import _get_user_clauses
                user_clauses = _get_user_clauses(user_id)
                now_utc = datetime.now(timezone.utc)
                sku_ops = []
                for m in main_skus:
                    m_code = (getattr(m, "main_sku", None) or (m.get("main_sku") if isinstance(m, dict) else "")).strip()
                    if m_code and m_code.upper() not in ("UNMATCHED", "UNKNOWN", "OTHER", "OTHER SKU"):
                        sub_skus_list = getattr(m, "sub_skus", []) or (m.get("sub_skus", []) if isinstance(m, dict) else [])
                        sub_kws = [
                            (getattr(s, "sku", None) or (s.get("sku") if isinstance(s, dict) else str(s))).strip()
                            for s in sub_skus_list
                            if (getattr(s, "sku", None) or (s.get("sku") if isinstance(s, dict) else str(s))).strip().upper() != "UNMATCHED"
                        ]
                        all_kws = list(dict.fromkeys(sub_kws))
                        if all_kws:
                            filt = {"$or": user_clauses, "sku_code": {"$regex": f"^\\s*{re.escape(m_code)}\\s*$", "$options": "i"}}
                            upd = {"$addToSet": {"keywords": {"$each": all_kws}}, "$set": {"updated_at": now_utc}}
                            if UpdateOne is not None and hasattr(db.user_skus, "bulk_write"):
                                sku_ops.append(UpdateOne(filt, upd))
                            else:
                                await db.user_skus.update_one(filt, upd)
                if sku_ops:
                    await db.user_skus.bulk_write(sku_ops, ordered=False)
        except Exception as e_db:
            logger.warning("Background DB persistence notice for job %s: %s", job_id, str(e_db))

        try:
            await master_sheet_service.record_batch_labels(
                user_id=user_id,
                job_id=job_id,
                labels=sorted_labels,
                marketplace=clean_mp,
                custom_pdf_name=formatted_pdf_name,
                is_printed=False,
            )
        except Exception as e_ms:
            logger.warning("Background Master Sheet recording error for job %s: %s", job_id, str(e_ms))
        finally:
            logger.info("Job %s background persistence finished in %.1fms", job_id, (time.perf_counter() - t_db_start) * 1000.0)


batch_processor = PDFBatchProcessor()
