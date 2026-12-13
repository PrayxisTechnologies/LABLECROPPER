"""PDF Label Cropping and Thermal Canvas Generation Service."""

from pathlib import Path
from typing import Dict, List, Optional, Tuple
import fitz  # PyMuPDF

# ==============================================================================
# 🖨️ THERMAL PRINTER SAFE PADDING SETTINGS (MANUAL CONTROLS)
# ==============================================================================
DEFAULT_PADDING_LEFT = 10.0    # Left margin in points (~3.5 mm)
DEFAULT_PADDING_TOP = 10.0     # Top margin in points (~3.5 mm)
DEFAULT_PADDING_RIGHT = 10.0   # Right margin in points (~3.5 mm)
DEFAULT_PADDING_BOTTOM = 10.0  # Bottom margin in points (~3.5 mm)
THERMAL_4X6_WIDTH_PT = 288.0   # 4 inch * 72 pt
THERMAL_4X6_HEIGHT_PT = 432.0  # 6 inch * 72 pt
# ==============================================================================


class PDFCropperService:
    """Extracts, crops, and renders shipping labels onto crisp vector thermal/tight PDF pages."""

    def __init__(self) -> None:
        self.is_implemented = True

    def place_label_on_thermal_page(
        self,
        src_doc: fitz.Document,
        src_page_num: int,
        crop_box: fitz.Rect,
        target_doc: fitz.Document,
        pad_left: float = DEFAULT_PADDING_LEFT,
        pad_top: float = DEFAULT_PADDING_TOP,
        pad_right: float = DEFAULT_PADDING_RIGHT,
        pad_bottom: float = DEFAULT_PADDING_BOTTOM,
        tight_crop: bool = False,
        fixed_4x6: bool = False,
    ) -> fitz.Page:
        """Render a cropped section of a source PDF page preserving 100% vector quality.

        - Default (4x6_thermal padded): preserves exact verified label box + minimal safe padding.
        - tight_crop=True: zero extra white margin, preserving exact cropped label aspect ratio.
        - fixed_4x6=True: uniform 288x432 pt canvas centered with keep_proportion=True (zero distortion).
        """
        box_w = max(10.0, crop_box.width)
        box_h = max(10.0, crop_box.height)

        if tight_crop:
            pad_left = pad_top = pad_right = pad_bottom = 0.0

        if fixed_4x6:
            page_width = THERMAL_4X6_WIDTH_PT
            page_height = THERMAL_4X6_HEIGHT_PT
            margin = 0.0 if tight_crop else 6.0
            avail_w = max(10.0, page_width - 2.0 * margin)
            avail_h = max(10.0, page_height - 2.0 * margin)
            scale = min(avail_w / box_w, avail_h / box_h)
            draw_w = box_w * scale
            draw_h = box_h * scale
            dx0 = (page_width - draw_w) * 0.5
            dy0 = (page_height - draw_h) * 0.5
            printable_rect = fitz.Rect(dx0, dy0, dx0 + draw_w, dy0 + draw_h)
        else:
            page_width = box_w + pad_left + pad_right
            page_height = box_h + pad_top + pad_bottom
            printable_rect = fitz.Rect(
                pad_left,
                pad_top,
                pad_left + box_w,
                pad_top + box_h,
            )

        target_page = target_doc.new_page(width=page_width, height=page_height)
        target_page.show_pdf_page(
            printable_rect,
            src_doc,
            src_page_num,
            clip=crop_box,
            keep_proportion=True,
        )
        return target_page

    def merge_cropped_pages(
        self,
        ordered_refs: List[Tuple[str, int]],
        output_pdf_path: Path,
        empty_message: str = "No shipping labels were extracted from the uploaded batch.",
    ) -> int:
        """Merge pre-cropped worker PDF pages in exact sequence via C-level insert_pdf()."""
        output_doc = fitz.open()
        open_chunk_docs: Dict[str, fitz.Document] = {}
        try:
            # Group consecutive pages from the same worker PDF chunk into contiguous range insert_pdf calls
            runs: List[Tuple[str, int, int]] = []
            for pdf_path, page_idx in ordered_refs:
                if runs and runs[-1][0] == pdf_path and runs[-1][2] + 1 == page_idx:
                    runs[-1] = (pdf_path, runs[-1][1], page_idx)
                else:
                    runs.append((pdf_path, page_idx, page_idx))

            for pdf_path, start_p, end_p in runs:
                src_doc = open_chunk_docs.get(pdf_path)
                if src_doc is None:
                    src_doc = fitz.open(pdf_path)
                    open_chunk_docs[pdf_path] = src_doc
                output_doc.insert_pdf(src_doc, from_page=start_p, to_page=end_p)

            total_pages = len(output_doc)
            if total_pages == 0:
                empty_page = output_doc.new_page(width=THERMAL_4X6_WIDTH_PT, height=THERMAL_4X6_HEIGHT_PT)
                empty_page.insert_text(fitz.Point(30, 200), empty_message, fontsize=10)

            output_doc.save(str(output_pdf_path), garbage=0, deflate=False)
            return total_pages
        finally:
            output_doc.close()
            for d in open_chunk_docs.values():
                try:
                    d.close()
                except Exception:
                    pass


pdf_cropper_service = PDFCropperService()
