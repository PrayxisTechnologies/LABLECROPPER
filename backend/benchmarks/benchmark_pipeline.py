"""Reproducible performance benchmark suite for LabelFlow PDF processing pipeline.

Compares single-process sequential chunks vs multi-process parallel worker pipeline
across 10, 100, 500, and 1000 labels, multi-file PDFs, with/without invoices, and mixed couriers.

Usage (from backend directory):
    python -m benchmarks.benchmark_pipeline
"""

import asyncio
import ctypes
import gc
import json
import os
import shutil
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path
from typing import Any, Dict, List

import fitz

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings
from app.schemas.processing import LabelOutputFormat, ProcessingConfig, SortCriterion
from app.services.pdf.job_tracker import job_progress_tracker
from app.services.pdf.processor import PDFBatchProcessor
from app.services.pdf.worker_pool import (
    get_process_pool,
    resolve_worker_count,
    shutdown_process_pool,
)


class _BenchUploadFile:
    def __init__(self, filename: str, data: bytes) -> None:
        self.filename = filename
        self._data = data
        self.content_type = "application/pdf"

    async def read(self) -> bytes:
        return self._data


def generate_synthetic_batch(
    num_labels: int,
    num_files: int = 1,
    with_invoice: bool = True,
) -> List[tuple[str, bytes]]:
    """Generate realistic multi-file Meesho A4 test datasets with mixed couriers & SKUs."""
    couriers = ["Valmo", "Shadowfax", "Delhivery", "Xpressbees", "Ekart"]
    skus = [
        "Brown Set 409 SET02-BL KKT",
        "Po10Green507",
        "Rospack 80ml 0181",
        "Pink Velvet 100ml",
        "Leather Pack 05",
    ]
    per_file = max(1, (num_labels + num_files - 1) // num_files)
    datasets: List[tuple[str, bytes]] = []
    idx = 0

    for f_i in range(num_files):
        if idx >= num_labels:
            break
        doc = fitz.open()
        take = min(per_file, num_labels - idx)
        for _ in range(take):
            page = doc.new_page(width=595.0, height=842.0)
            page.draw_rect(fitz.Rect(10, 12, 585, 395), color=(0, 0, 0), width=1.0)
            page.draw_rect(fitz.Rect(360, 50, 420, 110), color=(0, 0, 0), fill=(0, 0, 0))
            courier = couriers[idx % len(couriers)]
            sku = skus[idx % len(skus)]
            order_id = f"360810490907{idx:06d}_1"
            wbl_id = f"AWB{idx:012d}"

            page.insert_text(fitz.Point(20, 32), "Customer Address", fontsize=10)
            page.insert_text(fitz.Point(20, 48), f"Customer {idx}", fontsize=9)
            page.insert_text(fitz.Point(340, 32), courier, fontsize=11)
            page.insert_text(fitz.Point(340, 190), wbl_id, fontsize=10)
            page.insert_text(fitz.Point(20, 300), "Product Details", fontsize=9)
            page.insert_text(fitz.Point(20, 320), "SKU  Size  Qty  Color  Order No.", fontsize=8)
            page.insert_text(fitz.Point(20, 342), f"{sku}  Free Size  1  NA  {order_id}", fontsize=8)
            page.draw_line(fitz.Point(10, 372), fitz.Point(585, 372), color=(0, 0, 0), width=1.0)
            page.insert_text(fitz.Point(20, 386), "TAX INVOICE", fontsize=8)
            page.insert_text(fitz.Point(460, 386), "Original For Recipient", fontsize=8)

            if with_invoice:
                page.draw_rect(fitz.Rect(10, 460, 585, 790), color=(0, 0, 0), width=1.0)
                page.insert_text(fitz.Point(20, 480), "TAX INVOICE - GSTIN 08ABCDE1234F1Z5", fontsize=10)
            idx += 1

        datasets.append((f"bench_{f_i+1}.pdf", doc.tobytes()))
        doc.close()
    return datasets


def _get_process_rss_bytes() -> int:
    """Zero-overhead current process RSS/working-set measurement (includes PyMuPDF C heap)."""
    if os.name == "nt":
        try:
            class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", ctypes.c_ulong),
                    ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = _PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return int(counters.WorkingSetSize)
        except Exception:
            pass
    return 0


async def run_scenario(
    name: str,
    datasets: List[tuple[str, bytes]],
    use_parallel: bool,
    tmp_dir: Path,
) -> Dict[str, Any]:
    os.environ["STORAGE_DIR"] = str(tmp_dir)
    get_settings.cache_clear()

    processor = PDFBatchProcessor()
    config = ProcessingConfig(
        output_format=LabelOutputFormat.THERMAL_4X6,
        sort_by=SortCriterion.SKU_COURIER,
        remove_invoice=True,
        enable_sku_picklist=True,
    )
    user_skus = [
        {"sku_code": "BROWN", "keywords": ["Brown Set 409 SET02-BL KKT"], "aliases": [], "priority": 0, "is_active": True},
        {"sku_code": "GREEN", "keywords": ["Po10Green507"], "aliases": [], "priority": 0, "is_active": True},
        {"sku_code": "ROSPACK", "keywords": ["Rospack 80ml 0181"], "aliases": [], "priority": 0, "is_active": True},
    ]

    uploads = [_BenchUploadFile(fname, raw) for fname, raw in datasets]

    gc.collect()
    use_tracemalloc = os.name != "nt"
    rss_before = _get_process_rss_bytes()
    if use_tracemalloc:
        tracemalloc.start()

    t0 = time.perf_counter()
    resp = await processor.process_batch(
        files=uploads,
        config=config,
        user_skus=user_skus,
        user_id=None,
        use_parallel=use_parallel,
    )
    total_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    if use_tracemalloc:
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
    else:
        rss_after = _get_process_rss_bytes()
        peak_bytes = max(rss_after, rss_before)

    prog = job_progress_tracker.get_state(resp.job_id)
    metrics = prog.metrics if prog else {}

    return {
        "scenario": name,
        "mode": "parallel" if use_parallel else "sequential",
        "labels": resp.total_labels_generated,
        "upload_validate_ms": metrics.get("upload_validate_ms", 0.0),
        "inspect_cpu_ms": metrics.get("inspect_cpu_ms", 0.0),
        "crop_cpu_ms": metrics.get("crop_cpu_ms", 0.0),
        "workers_wall_ms": metrics.get("workers_wall_ms", 0.0),
        "merge_ms": metrics.get("merge_ms", 0.0),
        "dup_ms": metrics.get("duplicate_lookup_ms", 0.0),
        "total_ms": total_ms,
        "peak_ram_mb": round(peak_bytes / (1024 * 1024), 2),
        "workers": metrics.get("workers_used", 1),
    }


def _noop_warmup() -> int:
    return 1


async def _warmup_worker_pool() -> None:
    """Pre-spawn ProcessPoolExecutor workers so cold OS process startup doesn't skew steady-state runs."""
    workers = resolve_worker_count(total_pages=100, total_files=1)
    pool = get_process_pool(workers)
    if pool is None:
        return
    loop = asyncio.get_running_loop()
    await asyncio.gather(*(loop.run_in_executor(pool, _noop_warmup) for _ in range(workers)))


async def _drain_background_tasks() -> None:
    """Wait briefly for any fire-and-forget persistence tasks before starting the next scenario."""
    current = asyncio.current_task()
    pending = [t for t in asyncio.all_tasks() if t is not current and not t.done()]
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)


async def main() -> None:
    scenarios = [
        ("10_labels_single_pdf_with_invoice", 10, 1, True),
        ("100_labels_single_pdf_with_invoice", 100, 1, True),
        ("100_labels_20_pdfs_without_invoice", 100, 20, False),
        ("500_labels_10_pdfs_with_invoice", 500, 10, True),
        ("1000_labels_25_pdfs_with_invoice", 1000, 25, True),
    ]

    results: List[Dict[str, Any]] = []
    try:
        print("Warming up ProcessPoolExecutor workers...")
        await _warmup_worker_pool()

        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            for label, count, num_files, inv in scenarios:
                print(f"Generating dataset: {label} ({count} labels, {num_files} PDFs)...", flush=True)
                ds = generate_synthetic_batch(count, num_files=num_files, with_invoice=inv)
                print(f"  -> Running sequential ({count} labels)...", flush=True)
                seq_res = await run_scenario(label, ds, use_parallel=False, tmp_dir=tmp_path / label / "seq")
                await _drain_background_tasks()
                print(f"  <- Sequential done in {seq_res['total_ms']}ms | Running parallel ({count} labels)...", flush=True)
                par_res = await run_scenario(label, ds, use_parallel=True, tmp_dir=tmp_path / label / "par")
                await _drain_background_tasks()
                print(f"  <- Parallel done in {par_res['total_ms']}ms", flush=True)
                results.extend([seq_res, par_res])

        print("\n=== LabelFlow Pipeline Benchmark Results ===")
        print(json.dumps(results, indent=2))
    finally:
        await _drain_background_tasks()
        shutdown_process_pool()


if __name__ == "__main__":
    asyncio.run(main())
