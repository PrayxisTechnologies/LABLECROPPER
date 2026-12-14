"""Comprehensive accuracy and regression test suite for LabelFlow high-performance PDF engine."""

import asyncio
import io
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional

import fitz
import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.schemas.processing import LabelOutputFormat, ProcessingConfig, SortCriterion  # noqa: E402
from app.services.pdf.cropper import pdf_cropper_service  # noqa: E402
from app.services.pdf.inspector import pdf_inspector  # noqa: E402
from app.services.pdf.processor import PDFBatchProcessor  # noqa: E402
from app.services.sku_intelligence.engine import SKUIntelligenceEngine  # noqa: E402


class _MemoryUploadFile:
    """Minimal UploadFile-compatible async reader for test suites."""

    def __init__(self, filename: str, data: bytes) -> None:
        self.filename = filename
        self._data = data
        self.content_type = "application/pdf"

    async def read(self) -> bytes:
        return self._data


def _add_meesho_page(
    doc: fitz.Document,
    sku_text: str,
    courier: str,
    order_id: str,
    wbl_id: str,
    with_invoice: bool = True,
) -> None:
    """Create a realistic Meesho A4 vector label page with optional bottom GST Tax Invoice."""
    page = doc.new_page(width=595.0, height=842.0)
    # Outer label rectangle (Y: 12..395)
    page.draw_rect(fitz.Rect(10, 12, 585, 395), color=(0, 0, 0), width=1.2)
    # Inner QR square vector blocks
    page.draw_rect(fitz.Rect(360, 50, 420, 110), color=(0, 0, 0), fill=(0, 0, 0))
    # Barcode vertical bars
    for i in range(12):
        page.draw_rect(fitz.Rect(340 + i * 7, 140, 343 + i * 7, 175), color=(0, 0, 0), fill=(0, 0, 0))

    page.insert_text(fitz.Point(20, 32), "Customer Address", fontsize=10)
    page.insert_text(fitz.Point(20, 48), "Test Buyer", fontsize=9)
    page.insert_text(fitz.Point(20, 62), "123 Market Road, Bengaluru, KA 560001", fontsize=8)
    page.insert_text(fitz.Point(340, 32), courier, fontsize=11)
    page.insert_text(fitz.Point(340, 190), wbl_id, fontsize=10)
    page.insert_text(fitz.Point(20, 240), "If undelivered, return to:", fontsize=8)
    page.insert_text(fitz.Point(20, 255), "KKT Fragrances, Jaipur 302012", fontsize=8)
    page.insert_text(fitz.Point(20, 300), "Product Details", fontsize=9)
    page.insert_text(fitz.Point(20, 320), "SKU", fontsize=8)
    page.insert_text(fitz.Point(210, 320), "Size", fontsize=8)
    page.insert_text(fitz.Point(280, 320), "Qty", fontsize=8)
    page.insert_text(fitz.Point(330, 320), "Color", fontsize=8)
    page.insert_text(fitz.Point(400, 320), "Order No.", fontsize=8)

    page.insert_text(fitz.Point(20, 342), sku_text, fontsize=8)
    page.insert_text(fitz.Point(210, 342), "Free Size", fontsize=8)
    page.insert_text(fitz.Point(285, 342), "1", fontsize=8)
    page.insert_text(fitz.Point(330, 342), "NA", fontsize=8)
    page.insert_text(fitz.Point(400, 342), order_id, fontsize=8)

    page.draw_line(fitz.Point(10, 372), fitz.Point(585, 372), color=(0, 0, 0), width=1.0)
    page.insert_text(fitz.Point(20, 386), "TAX INVOICE", fontsize=8)
    page.insert_text(fitz.Point(460, 386), "Original For Recipient", fontsize=8)

    if with_invoice:
        # Lower GST tax invoice table starting at Y >= 460
        page.draw_rect(fitz.Rect(10, 460, 585, 790), color=(0, 0, 0), width=1.0)
        page.insert_text(fitz.Point(20, 480), "TAX INVOICE - GSTIN 08ABCDE1234F1Z5", fontsize=10)
        page.insert_text(fitz.Point(20, 505), "Taxable Value Rs 249.00 IGST 18% Total Inclusive of Taxes", fontsize=9)


def _add_standalone_invoice_page(doc: fitz.Document) -> None:
    """Create a standalone GST invoice page without any shipping label."""
    page = doc.new_page(width=595.0, height=842.0)
    page.insert_text(fitz.Point(20, 40), "TAX INVOICE", fontsize=12)
    page.insert_text(fitz.Point(20, 65), "Original For Recipient", fontsize=10)
    page.insert_text(fitz.Point(20, 90), "Bill To: Customer GSTIN 29XYZ", fontsize=9)


def _build_pdf_bytes(builder_fn) -> bytes:
    doc = fitz.open()
    try:
        builder_fn(doc)
        return doc.tobytes()
    finally:
        doc.close()


def test_exact_crop_boundaries_and_invoice_removal():
    pdf_bytes = _build_pdf_bytes(
        lambda d: _add_meesho_page(
            d,
            sku_text="Brown Set 409 SET02-BL KKT",
            courier="Delhivery",
            order_id="360810490907873856_1",
            wbl_id="DLV1234567890",
            with_invoice=True,
        )
    )
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        res = pdf_inspector.inspect_page(doc[0], 0)
        assert res.layout_type == "split_label_invoice"
        assert res.label_rect is not None
        assert res.label_rect.y0 <= 12.0
        assert 385.0 <= res.label_rect.y1 <= 410.0
        assert res.extracted_sku == "Brown Set 409 SET02-BL KKT"
        assert "GSTIN 08ABCDE1234F1Z5" not in res.full_text
    finally:
        doc.close()


def test_output_dimensions_thermal_vs_tight_crop_and_vector_preservation(tmp_path: Path):
    pdf_bytes = _build_pdf_bytes(
        lambda d: _add_meesho_page(
            d,
            sku_text="Rospack 80ml 0181",
            courier="Valmo",
            order_id="440011223344556677_1",
            wbl_id="VL0085864655841",
            with_invoice=True,
        )
    )
    src = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        crop_box = pdf_inspector.inspect_page(src[0], 0).label_rect
        assert crop_box is not None
        src_aspect = crop_box.width / crop_box.height

        # 1. Tight crop mode preserves exact aspect ratio & zero padding
        tight_doc = fitz.open()
        pdf_cropper_service.place_label_on_thermal_page(src, 0, crop_box, tight_doc, tight_crop=True)
        tp = tight_doc[0]
        assert abs(tp.rect.width - crop_box.width) < 0.1
        assert abs(tp.rect.height - crop_box.height) < 0.1
        assert abs((tp.rect.width / tp.rect.height) - src_aspect) < 0.01
        assert len(tp.get_drawings()) > 0  # Vector barcode & QR shapes preserved
        assert "VL0085864655841" in tp.get_text("text")
        tight_doc.close()

        # 2. Fixed 4x6 mode produces exact 288x432 pt dimensions
        thermal_doc = fitz.open()
        pdf_cropper_service.place_label_on_thermal_page(src, 0, crop_box, thermal_doc, fixed_4x6=True)
        fp = thermal_doc[0]
        assert abs(fp.rect.width - 288.0) < 0.1
        assert abs(fp.rect.height - 432.0) < 0.1
        thermal_doc.close()
    finally:
        src.close()


def test_sku_matching_longest_priority_and_unmatched():
    user_skus = [
        {"sku_code": "ROSPACK", "keywords": ["rospack"], "aliases": [], "priority": 0, "is_active": True},
        {"sku_code": "BROWN", "keywords": ["Brown Set 409 SET02-BL KKT", "rspk10brown002"], "aliases": [], "priority": 1, "is_active": True},
        {"sku_code": "GREEN", "keywords": ["Po10Green507"], "aliases": [], "priority": 0, "is_active": True},
    ]
    engine = SKUIntelligenceEngine(user_skus=user_skus)

    sku1, _, _, _, _ = engine.match_label_text("Product Details SKU Brown Set 409 SET02-BL KKT", candidate_sku="Brown Set 409 SET02-BL KKT")
    assert sku1 == "BROWN"

    sku2, _, _, _, _ = engine.match_label_text("Product Details SKU Unknown Fragrance XYZ", candidate_sku="Unknown Fragrance XYZ")
    assert sku2 is None


def test_parallel_batch_sorting_corrupted_pdf_cleanup_and_order(tmp_path: Path, monkeypatch):
    async def _run():
        monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
        from app.core.config import get_settings
        get_settings.cache_clear()

        pdf1 = _build_pdf_bytes(
            lambda d: [
                _add_meesho_page(d, "Po10Green507", "Shadowfax", "100000000000000001_1", "SF1000000001", with_invoice=True),
                _add_standalone_invoice_page(d),
                _add_meesho_page(d, "Brown Set 409 SET02-BL KKT", "Valmo", "100000000000000002_1", "VL1000000002", with_invoice=True),
            ]
        )
        pdf2 = _build_pdf_bytes(
            lambda d: [
                _add_meesho_page(d, "Custom Unrecognized SKU 99", "Valmo", "100000000000000003_1", "VL1000000003", with_invoice=False),
            ]
        )
        corrupted = b"%PDF-1.4\nTHIS IS CORRUPTED GARBAGE BYTES"

        user_skus = [
            {"sku_code": "GREEN", "keywords": ["Po10Green507"], "aliases": [], "priority": 0, "is_active": True},
            {"sku_code": "BROWN", "keywords": ["Brown Set 409 SET02-BL KKT"], "aliases": [], "priority": 0, "is_active": True},
        ]

        processor = PDFBatchProcessor()
        config = ProcessingConfig(
            output_format=LabelOutputFormat.THERMAL_4X6,
            sort_by=SortCriterion.SKU_COURIER,
            remove_invoice=True,
            enable_sku_picklist=True,
        )

        resp = await processor.process_batch(
            files=[
                _MemoryUploadFile("batch1.pdf", pdf1),
                _MemoryUploadFile("corrupted.pdf", corrupted),
                _MemoryUploadFile("batch2.pdf", pdf2),
            ],
            config=config,
            user_skus=user_skus,
            user_id=None,
            use_parallel=False,
        )

        # All 3 valid labels extracted; 1 standalone invoice + 3 split A4 pages removed/cropped; 1 corrupted file skipped safely
        assert resp.total_labels_generated == 3
        assert resp.total_invoices_removed == 4
        assert any("corrupted.pdf" in w for w in resp.warnings)

        job_dir = tmp_path / "jobs" / resp.job_id
        out_pdf = job_dir / "labels_thermal_4x6.pdf"
        assert out_pdf.exists()
        # Temporary chunk dir cleaned up
        assert not (job_dir / "_tmp_workers").exists()

        # Check output order: BROWN first, GREEN second, UNKNOWN ('Custom Unrecognized SKU 99') last; no GST invoice text
        merged = fitz.open(str(out_pdf))
        try:
            assert len(merged) == 3
            texts = [merged[i].get_text("text") for i in range(3)]
            assert "Brown Set 409 SET02-BL KKT" in texts[0]
            assert "Po10Green507" in texts[1]
            assert "Custom Unrecognized SKU 99" in texts[2]
            for t in texts:
                assert "GSTIN 08ABCDE1234F1Z5" not in t
        finally:
            merged.close()

    asyncio.run(_run())


def test_worker_failure_recovery_and_large_batch_merge(tmp_path: Path, monkeypatch):
    async def _run():
        monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
        from app.core.config import get_settings
        get_settings.cache_clear()

        # Create 25-page PDF batch and test chunk merge ordering
        def _build_many(doc: fitz.Document) -> None:
            couriers = ["Valmo", "Shadowfax", "Delhivery", "Xpressbees"]
            for i in range(25):
                _add_meesho_page(
                    doc,
                    sku_text=f"Po10Green{i:03d}" if i % 2 == 0 else f"BrownSet{i:03d}",
                    courier=couriers[i % len(couriers)],
                    order_id=f"990000000000000{i:03d}_1",
                    wbl_id=f"AWB9900000{i:03d}",
                    with_invoice=True,
                )

        pdf_bytes = _build_pdf_bytes(_build_many)
        processor = PDFBatchProcessor()
        config = ProcessingConfig(
            output_format=LabelOutputFormat.TIGHT_CROP,
            sort_by=SortCriterion.ORIGINAL,
            remove_invoice=True,
            enable_sku_picklist=True,
        )

        resp = await processor.process_batch(
            files=[_MemoryUploadFile("bulk_25.pdf", pdf_bytes)],
            config=config,
            use_parallel=True,
        )
        assert resp.total_labels_generated == 25
        assert not (tmp_path / "jobs" / resp.job_id / "_tmp_workers").exists()

        out_pdf = tmp_path / "jobs" / resp.job_id / "labels_thermal_4x6.pdf"
        merged = fitz.open(str(out_pdf))
        try:
            assert len(merged) == 25
            # Verify original page order preserved after chunk merge
            assert "990000000000000000_1" in merged[0].get_text("text")
            assert "990000000000000024_1" in merged[24].get_text("text")
        finally:
            merged.close()

    asyncio.run(_run())


def test_flipkart_single_pass_crop_without_invoice():
    def _build_fk(doc: fitz.Document) -> None:
        page = doc.new_page(width=595.0, height=842.0)
        page.draw_rect(fitz.Rect(188, 25, 407, 400), color=(0, 0, 0), width=1.2)
        page.insert_text(fitz.Point(195, 45), "E-Kart Logistics", fontsize=10)
        page.insert_text(fitz.Point(195, 65), "Ordered through Flipkart", fontsize=8)
        page.insert_text(fitz.Point(195, 85), "FMPC1234567890", fontsize=9)
        page.insert_text(fitz.Point(195, 105), "OD339382640289415100", fontsize=9)
        page.insert_text(fitz.Point(195, 385), "Not for resale. Printed at 2026", fontsize=7)
        # Dashed line & bottom invoice
        page.draw_line(fitz.Point(50, 420), fitz.Point(540, 420), dashes="[3 3] 0", color=(0, 0, 0))
        page.insert_text(fitz.Point(195, 460), "Tax Invoice GSTIN 29FKART", fontsize=9)

    pdf_bytes = _build_pdf_bytes(_build_fk)
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        res = pdf_inspector.inspect_page(doc[0], 0)
        assert res.marketplace == "Flipkart"
        assert res.label_rect is not None
        assert res.label_rect.y1 < 420.0
        assert "Tax Invoice GSTIN" not in res.full_text
    finally:
        doc.close()


def test_simulated_worker_crash_recovery(tmp_path: Path, monkeypatch):
    async def _run():
        monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
        monkeypatch.setenv("PDF_CHUNK_PAGES", "4")
        from app.core.config import get_settings
        get_settings.cache_clear()

        def _build_twelve(doc: fitz.Document) -> None:
            for i in range(12):
                _add_meesho_page(
                    doc,
                    sku_text=f"SKU{i}",
                    courier="Valmo",
                    order_id=f"550000000000000{i:03d}_1",
                    wbl_id=f"VL5500000{i:03d}",
                )

        class _FailingExecutor:
            def submit(self, *args, **kwargs):
                raise RuntimeError("Simulated worker process crash")

        import app.services.pdf.processor as proc_mod
        monkeypatch.setattr(proc_mod, "get_process_pool", lambda _w: _FailingExecutor())

        pdf_bytes = _build_pdf_bytes(_build_twelve)
        processor = PDFBatchProcessor()
        resp = await processor.process_batch(
            files=[_MemoryUploadFile("crash_test.pdf", pdf_bytes)],
            config=ProcessingConfig(sort_by=SortCriterion.ORIGINAL, remove_invoice=True),
            use_parallel=True,
        )
        assert resp.total_labels_generated == 12
        assert not (tmp_path / "jobs" / resp.job_id / "_tmp_workers").exists()

    asyncio.run(_run())


def test_duplicate_detection_ignores_missing_identifiers_and_isolates_user(tmp_path: Path, monkeypatch):
    async def _run():
        monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
        from app.core.config import get_settings
        get_settings.cache_clear()

        class _MockCursor:
            def __init__(self, docs: List[dict]):
                self._docs = docs

            def limit(self, _n: int):
                return self

            def __aiter__(self):
                async def _gen():
                    for d in self._docs:
                        yield d
                return _gen()

        class _MockCol:
            def __init__(self, docs: List[dict]):
                self._docs = docs

            def find(self, query: dict, projection=None):
                # Verify query enforces user isolation, excludes trashed/unprinted, and never matches blank order/wbl
                raw_str = str(query)
                assert "user_123" in raw_str
                return _MockCursor([d for d in self._docs if d.get("user_id") == "user_123" and d.get("is_printed") is not False and not d.get("is_trashed")])

        class _MockDB:
            def __init__(self):
                self.label_duplicate_index = _MockCol([
                    {"user_id": "user_123", "order_id": "880000000000000001_1", "wbl_id": "", "sku": "BROWN", "courier": "Valmo", "job_id": "prev1", "is_printed": True, "is_trashed": False},
                    {"user_id": "other_user", "order_id": "880000000000000002_1", "wbl_id": "", "sku": "GREEN", "courier": "Valmo", "job_id": "prev2", "is_printed": True, "is_trashed": False},
                    {"user_id": "user_123", "order_id": "", "wbl_id": "", "sku": "EMPTY", "courier": "Valmo", "job_id": "prev3", "is_printed": True, "is_trashed": False},
                ])
                self.master_labels = _MockCol([])
                self.processing_jobs = type("_PJ", (), {"count_documents": staticmethod(lambda *_a, **_kw: asyncio.sleep(0, result=0))})()

        import app.services.pdf.processor as proc_mod
        monkeypatch.setattr(proc_mod, "get_db", lambda: _MockDB())

        pdf_bytes = _build_pdf_bytes(
            lambda d: [
                _add_meesho_page(d, "Brown Set 1", "Valmo", "880000000000000001_1", "VL880000001"),
                _add_meesho_page(d, "Green Set 2", "Valmo", "880000000000000002_1", "VL880000002"),
                # Label with no order_id and no waybill must NEVER match empty duplicate records
                _add_meesho_page(d, "Pink Set 3", "Delhivery", "", ""),
            ]
        )

        processor = PDFBatchProcessor()
        resp = await processor.process_batch(
            files=[_MemoryUploadFile("dup_test.pdf", pdf_bytes)],
            config=ProcessingConfig(sort_by=SortCriterion.ORIGINAL, remove_invoice=True),
            user_id="user_123",
            use_parallel=False,
        )
        assert resp.has_duplicates is True
        assert len(resp.duplicate_labels) == 1
        assert resp.duplicate_labels[0].order_id == "880000000000000001_1"

    asyncio.run(_run())


def test_flipkart_sku_extraction_avoids_unmatched_seller_and_populates_pages(tmp_path: Path, monkeypatch):
    async def _run():
        monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
        from app.core.config import get_settings
        get_settings.cache_clear()

        def _build_fk_real_table(doc: fitz.Document) -> None:
            page = doc.new_page(width=595.0, height=842.0)
            page.draw_rect(fitz.Rect(188, 25, 407, 405), color=(0, 0, 0), width=1.2)
            page.insert_text(fitz.Point(195, 45), "E-Kart Logistics", fontsize=10)
            page.insert_text(fitz.Point(195, 65), "Ordered through Flipkart", fontsize=8)
            page.insert_text(fitz.Point(195, 85), "FMPC9988776655", fontsize=9)
            page.insert_text(fitz.Point(195, 105), "OD449382640289415100", fontsize=9)
            # Header without '|' pipe separators, and 'Order ID: Seller' decoy to verify word rejection
            page.insert_text(fitz.Point(195, 290), "Order ID: Seller", fontsize=7)
            page.insert_text(fitz.Point(195, 315), "SKU ID", fontsize=8)
            page.insert_text(fitz.Point(270, 315), "Description", fontsize=8)
            page.insert_text(fitz.Point(375, 315), "QTY", fontsize=8)
            page.insert_text(fitz.Point(195, 332), "1", fontsize=8)
            page.insert_text(fitz.Point(210, 332), "Rospack.pck10.FK99", fontsize=8)
            page.insert_text(fitz.Point(272, 332), "Perfume Combo Pack", fontsize=8)
            page.insert_text(fitz.Point(380, 332), "2", fontsize=8)
            page.insert_text(fitz.Point(195, 392), "Not for resale. Printed at 2026", fontsize=7)
            page.draw_line(fitz.Point(50, 425), fitz.Point(540, 425), dashes="[3 3] 0", color=(0, 0, 0))
            page.insert_text(fitz.Point(195, 460), "Tax Invoice GSTIN 29FKART", fontsize=9)

        pdf_bytes = _build_pdf_bytes(_build_fk_real_table)
        processor = PDFBatchProcessor()
        resp = await processor.process_batch(
            files=[_MemoryUploadFile("fk_sku_test.pdf", pdf_bytes)],
            config=ProcessingConfig(sort_by=SortCriterion.ORIGINAL, remove_invoice=True),
            use_parallel=False,
        )
        assert resp.total_labels_generated == 1
        sku_names = [s.sku for s in resp.all_skus]
        assert "Rospack.pck10.FK99" in sku_names
        assert all("UNMATCHED" not in s.upper() and "SELLER" not in s.upper() for s in sku_names)
        assert resp.all_skus[0].page_numbers == [1]

    asyncio.run(_run())


def test_snapdeal_suborder_code_pipe_sku_extraction(tmp_path: Path, monkeypatch):
    async def _run():
        monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
        from app.core.config import get_settings
        get_settings.cache_clear()

        def _build_sd_suborder_label(doc: fitz.Document) -> None:
            page = doc.new_page(width=288.0, height=432.0)
            page.draw_rect(fitz.Rect(6, 6, 282, 426), color=(0, 0, 0), width=1.0)
            page.insert_text(fitz.Point(16, 40), "SHADOWFAX", fontsize=10)
            page.insert_text(fitz.Point(16, 65), "SF4649109120SDM", fontsize=9)
            page.insert_text(fitz.Point(16, 110), "DELIVERY ADDRESS", fontsize=9)
            page.insert_text(fitz.Point(16, 126), "Golu, Kasturba Nagar Delhi", fontsize=8)
            page.insert_text(fitz.Point(16, 142), "PIN 110032", fontsize=8)
            page.insert_text(fitz.Point(45, 175), "SUBORDER CODE", fontsize=8)
            page.insert_text(fitz.Point(225, 175), "QUANTITY", fontsize=8)
            page.insert_text(fitz.Point(25, 200), "77163553039 | RSPKPO10GREEN01", fontsize=8)
            page.insert_text(fitz.Point(242, 200), "1", fontsize=8)
            page.insert_text(fitz.Point(16, 250), "SELLER ADDRESS", fontsize=8)
            page.insert_text(fitz.Point(150, 245), "Snapdeal Reference No", fontsize=8)

        pdf_bytes = _build_pdf_bytes(_build_sd_suborder_label)
        processor = PDFBatchProcessor()
        resp = await processor.process_batch(
            files=[_MemoryUploadFile("sd_suborder_sku.pdf", pdf_bytes)],
            config=ProcessingConfig(sort_by=SortCriterion.ORIGINAL, remove_invoice=True),
            use_parallel=False,
        )
        assert resp.total_labels_generated == 1
        sku_names = [s.sku for s in resp.all_skus]
        assert "RSPKPO10GREEN01" in sku_names
        assert all("SKU not found" not in s and "77163553039" not in s for s in sku_names)
        assert resp.all_skus[0].quantity == 1

    asyncio.run(_run())


def test_flipkart_centered_pipe_header_excludes_de_parfum_and_resorts(tmp_path: Path, monkeypatch):
    async def _run():
        monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
        from app.core.config import get_settings
        get_settings.cache_clear()

        def _build_fk_centered_pipe_batch(doc: fitz.Document) -> None:
            # Page 1: PINK label with centered 'SKU ID | Description' and wrapped 'de Parfum - 40'
            p1 = doc.new_page(width=595.0, height=842.0)
            p1.draw_rect(fitz.Rect(188, 25, 407, 405), color=(0, 0, 0), width=1.2)
            p1.insert_text(fitz.Point(195, 45), "E-Kart Logistics", fontsize=10)
            p1.insert_text(fitz.Point(195, 65), "Ordered through Flipkart", fontsize=8)
            p1.insert_text(fitz.Point(195, 85), "FMPC6861374567", fontsize=9)
            p1.insert_text(fitz.Point(195, 105), "OD449382640289415101", fontsize=9)
            # Centered header ('SKU' at x=240, 'Description' at x=268) while data starts at x=191
            p1.insert_text(fitz.Point(240, 305), "SKU ID | Description", fontsize=8)
            p1.insert_text(fitz.Point(385, 305), "QTY", fontsize=8)
            p1.insert_text(fitz.Point(191, 322), "1 PERFUME-ROSPACK-_PO5-BD-PINK_40ML109 | ROSPACK Dubai", fontsize=7.5)
            p1.insert_text(fitz.Point(196, 333), "Mirage Eau de Parfum - 40", fontsize=7.5)
            p1.insert_text(fitz.Point(388, 322), "1", fontsize=8)
            p1.insert_text(fitz.Point(195, 392), "Not for resale. Printed at 1159 hrs, 14/12/26", fontsize=7)
            p1.draw_line(fitz.Point(50, 425), fitz.Point(540, 425), dashes="[3 3] 0", color=(0, 0, 0))
            p1.insert_text(fitz.Point(195, 460), "Tax Invoice GSTIN 08FIYPD", fontsize=9)

            # Page 2: GREEN label
            p2 = doc.new_page(width=595.0, height=842.0)
            p2.draw_rect(fitz.Rect(188, 25, 407, 405), color=(0, 0, 0), width=1.2)
            p2.insert_text(fitz.Point(195, 45), "E-Kart Logistics", fontsize=10)
            p2.insert_text(fitz.Point(195, 65), "Ordered through Flipkart", fontsize=8)
            p2.insert_text(fitz.Point(195, 85), "FMPC6861374568", fontsize=9)
            p2.insert_text(fitz.Point(195, 105), "OD449382640289415102", fontsize=9)
            p2.insert_text(fitz.Point(240, 305), "SKU ID | Description", fontsize=8)
            p2.insert_text(fitz.Point(385, 305), "QTY", fontsize=8)
            p2.insert_text(fitz.Point(191, 322), "1 PERFUME-ROSPACK_GREEN-10_80ML_0019 | ROSPACK Green", fontsize=7.5)
            p2.insert_text(fitz.Point(388, 322), "1", fontsize=8)
            p2.insert_text(fitz.Point(195, 392), "Not for resale. Printed at 1159 hrs, 14/12/26", fontsize=7)
            p2.draw_line(fitz.Point(50, 425), fitz.Point(540, 425), dashes="[3 3] 0", color=(0, 0, 0))
            p2.insert_text(fitz.Point(195, 460), "Tax Invoice GSTIN 08FIYPD", fontsize=9)

        user_skus = [
            {"sku_code": "PINK", "keywords": ["PINK", "PERFUME-ROSPACK-_PO5-BD-PINK_40ML109"], "is_active": True},
            {"sku_code": "GREEN", "keywords": ["GREEN", "PERFUME-ROSPACK_GREEN-10_80ML_0019"], "is_active": True},
        ]

        pdf_bytes = _build_pdf_bytes(_build_fk_centered_pipe_batch)
        processor = PDFBatchProcessor()
        resp = await processor.process_batch(
            files=[_MemoryUploadFile("fk_centered_pipe.pdf", pdf_bytes)],
            config=ProcessingConfig(
                sort_by=SortCriterion.MARKETPLACE_SKU_COURIER,
                remove_invoice=True,
                excluded_main_skus=["GREEN"],
            ),
            user_skus=user_skus,
            use_parallel=False,
        )
        assert resp.total_labels_detected == 2
        assert resp.total_labels_generated == 1
        sku_names = [s.sku for s in resp.all_skus]
        assert "PERFUME-ROSPACK-_PO5-BD-PINK_40ML109" in sku_names
        assert all("DE PARFUM" not in s.upper() for s in sku_names)
        assert all(s.quantity == 1 for s in resp.all_skus)

    asyncio.run(_run())


def test_stale_or_deleted_sku_decisions_ignored_unless_active():
    """Unsaved splits or deleted SKUs lingering in sku_decisions must NEVER match if not active in user_skus."""
    user_skus = [
        {"sku_code": "GREEN", "keywords": ["green"], "aliases": [], "priority": 0, "is_active": True},
    ]
    stale_decisions = [
        {
            "normalized_product_text": "perfume rospack green 10 80ml bd19",
            "chosen_sku": "PERFUME-ROSPACK_GREEN-10_80ML_BD19",
        },
        {
            "normalized_product_text": "deletedsku01",
            "chosen_sku": "DELETED_SKU",
        },
    ]
    engine = SKUIntelligenceEngine(user_skus=user_skus, user_decisions=stale_decisions)
    assert "perfume rospack green 10 80ml bd19" not in engine.decisions_map
    assert "deletedsku01" not in engine.decisions_map

    # Unsaved/deleted SKU cannot come back as a phantom group
    matched_deleted, _, _, _, _ = engine.match_label_text("Product Details DELETEDSKU01", candidate_sku="DELETEDSKU01")
    assert matched_deleted is None

    # Only the active SKU in Personal SKU Database ('GREEN') matches via active keyword
    matched_green, _, _, _, _ = engine.match_label_text(
        "SKU ID PERFUME-ROSPACK_GREEN-10_80ML_BD19",
        candidate_sku="PERFUME-ROSPACK_GREEN-10_80ML_BD19",
    )
    assert matched_green == "GREEN"




