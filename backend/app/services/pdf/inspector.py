"""PDF page inspection, text extraction, and layout detection service."""

import re
from typing import Any, Dict, List, Optional, Tuple
import fitz  # PyMuPDF

# Standard 4x6 inch dimensions in points (72 points/inch)
THERMAL_WIDTH_PT = 288.0
THERMAL_HEIGHT_PT = 432.0
THERMAL_ASPECT_RATIO = THERMAL_WIDTH_PT / THERMAL_HEIGHT_PT  # ~0.6667
DIMENSION_TOLERANCE_PT = 36.0

# Precompiled regex patterns for maximum throughput
RE_GENUINE_SHIPPING_LABEL = re.compile(
    r"\b(customer\s*address|if\s*undelivered,\s*return\s*to|if\s*undelivered\s*return|delivery\s*address|deliver\s*to\b)\b",
    re.I,
)

RE_SHIPPING_INDICATORS = re.compile(
    r"\b(customer\s*address|deliver\s*to|delivery\s*address|"
    r"if\s*undelivered|payable\s*amount|awb|tracking|destination\s*code|return\s*code|"
    r"delhivery|shadowfax|xpressbees|ekart|valmo|ecom\s*express|blue\s*dart|dtdc|"
    r"prepaid\s*:\s*do\s*not\s*collect\s*cash|do\s*not\s*collect\s*cash|cash\s*on\s*delivery|"
    r"product\s*details|free\s*size)\b",
    re.I,
)

RE_PRODUCT_DETAILS = re.compile(
    r"\b(product\s*details|order\s*no\b|sub\s*order|sku\b)\b",
    re.I,
)

RE_TAX_INVOICE_HEADER = re.compile(
    r"\b(tax\s*invoice|bill\s*of\s*supply|original\s*for\s*recipient|triplicate\s*for\s*supplier|duplicate\s*for\s*transporter)\b",
    re.I,
)

RE_INVOICE_TABLE_START = re.compile(
    r"\b(bill\s*to|sold\s*by|taxable\s*value|hsn\s*code|description\s*of\s*goods|gstin\b|invoice\s*no\b|authorized\s*signatory)\b",
    re.I,
)

# ==============================================================================
# ✂️ MEESHO A4 LABEL CROP BOUNDS (DYNAMIC TOP & BOTTOM DETECTION)
# ==============================================================================
# Standard Meesho A4 page (595.3 x 841.9 pt) margin bounds:
# X0 = Left margin (4.0 pt - outer black border se 3.5 pt safe margin)
# Y0 = Top margin (4.0 pt - top outer black border line se safe breathing distance)
# X1 = Right margin (591.0 pt - right outer black border ke 3.5 pt baad)
# Y1 = Dynamic bottom cutoff! Har page par 'TAX INVOICE' / 'Original For Recipient'
#      search karke table ke exact bottom black border line par cutoff lagaya jata hai
#      taaki Product Details table aur TAX INVOICE wali line 100% complete aaye!
MEESHO_CROP_X0 = 4.0
MEESHO_CROP_Y0 = 4.0
MEESHO_CROP_X1 = 591.0
MEESHO_DEFAULT_CROP_Y1 = 390.0
MEESHO_CROP_Y1 = MEESHO_DEFAULT_CROP_Y1  # Backward compatibility
# ==============================================================================


class PageInspectionResult:
    """Detailed structural analysis of a single PDF page."""

    __slots__ = (
        "page_number",
        "width",
        "height",
        "rotation",
        "layout_type",
        "label_rect",
        "invoice_rect",
        "is_safe_to_crop",
        "is_flagged_for_review",
        "review_reason",
        "full_text",
        "top_half_text",
        "bottom_half_text",
        "text_blocks",
        "marketplace",
        "extracted_sku",
        "extracted_qty",
    )

    def __init__(
        self,
        page_number: int,
        width: float,
        height: float,
        rotation: int,
        layout_type: str,
        label_rect: Optional[fitz.Rect],
        invoice_rect: Optional[fitz.Rect],
        is_safe_to_crop: bool,
        is_flagged_for_review: bool,
        review_reason: Optional[str] = None,
        full_text: str = "",
        top_half_text: str = "",
        bottom_half_text: str = "",
        text_blocks: Optional[List[Tuple[float, float, float, float, str, int, int]]] = None,
        marketplace: str = "Meesho",
        extracted_sku: Optional[str] = None,
        extracted_qty: int = 1,
    ):
        self.page_number = page_number
        self.width = width
        self.height = height
        self.rotation = rotation
        self.layout_type = layout_type  # 'full_label', 'split_label_invoice', 'tax_invoice', 'ambiguous'
        self.label_rect = label_rect
        self.invoice_rect = invoice_rect
        self.is_safe_to_crop = is_safe_to_crop
        self.is_flagged_for_review = is_flagged_for_review
        self.review_reason = review_reason
        self.full_text = full_text
        self.top_half_text = top_half_text
        self.bottom_half_text = bottom_half_text
        self.text_blocks = text_blocks or []
        self.marketplace = marketplace
        self.extracted_sku = extracted_sku
        self.extracted_qty = extracted_qty


class PDFPageInspector:
    """High-speed inspector analyzing PDF pages for shipping label and invoice boundaries."""

    @staticmethod
    def _group_words_into_lines(
        words: List[Tuple],
        y_min: float = 0.0,
        y_max: float = 99999.0,
        y_tol: float = 4.0,
    ) -> List[Tuple[float, List[Tuple]]]:
        """Group PyMuPDF word tuples into visual reading-order lines [(mid_y, [words...]), ...]."""
        filtered = [w for w in words if w[1] >= y_min and w[1] <= y_max and (w[4] or "").strip()]
        if not filtered:
            return []
        filtered.sort(key=lambda w: ((w[1] + w[3]) * 0.5, w[0]))
        lines: List[Tuple[float, List[Tuple]]] = []
        cur_words: List[Tuple] = []
        cur_y: Optional[float] = None
        for w in filtered:
            mid_y = (w[1] + w[3]) * 0.5
            if cur_y is None or abs(mid_y - cur_y) <= y_tol:
                cur_words.append(w)
                if cur_y is None:
                    cur_y = mid_y
            else:
                cur_words.sort(key=lambda x: x[0])
                lines.append((cur_y, cur_words))
                cur_words = [w]
                cur_y = mid_y
        if cur_words and cur_y is not None:
            cur_words.sort(key=lambda x: x[0])
            lines.append((cur_y, cur_words))
        return lines

    @staticmethod
    def _find_line_y_in_words(
        lines: List[Tuple[float, List[Tuple]]],
        phrases_lower: Tuple[str, ...],
        y_min: float,
        y_max: float,
    ) -> Optional[float]:
        """Find bottom y1 of the first line containing any target phrase inside [y_min, y_max]."""
        for mid_y, line_words in lines:
            if mid_y < y_min or mid_y > y_max:
                continue
            line_text = " ".join(w[4] for w in line_words).lower()
            for ph in phrases_lower:
                if ph in line_text:
                    return max(w[3] for w in line_words)
        return None

    @staticmethod
    def _search_phrase_rects_in_lines(
        lines: List[Tuple[float, List[Tuple]]],
        phrase: str,
    ) -> List[fitz.Rect]:
        """Fast in-memory replacement for page.search_for() using already-extracted word lines."""
        ph_low = phrase.strip().lower()
        if not ph_low:
            return []
        hits: List[fitz.Rect] = []
        for _, lw in lines:
            joined = " ".join(w[4] for w in lw).lower()
            if ph_low in joined:
                # Approximate bounding rect covering matching words or whole line segment
                matched_words = [
                    w for w in lw if any(tok in w[4].lower() for tok in ph_low.split())
                ]
                use_words = matched_words or lw
                hits.append(
                    fitz.Rect(
                        min(w[0] for w in use_words),
                        min(w[1] for w in use_words),
                        max(w[2] for w in use_words),
                        max(w[3] for w in use_words),
                    )
                )
        return hits

    @staticmethod
    def _text_from_lines_in_rect(
        lines: List[Tuple[float, List[Tuple]]],
        clip_rect: fitz.Rect,
    ) -> str:
        """Reconstruct reading-order text inside clip_rect from pre-extracted word lines (0 PyMuPDF calls)."""
        out_lines: List[str] = []
        x0, y0, x1, y1 = clip_rect.x0 - 2.0, clip_rect.y0 - 2.0, clip_rect.x1 + 2.0, clip_rect.y1 + 2.0
        for mid_y, lw in lines:
            if mid_y < y0 or mid_y > y1:
                continue
            words_in = [w[4] for w in lw if w[0] >= x0 and w[2] <= x1]
            if words_in:
                out_lines.append(" ".join(words_in))
        return "\n".join(out_lines).strip()

    @staticmethod
    def _extract_meesho_product_sku_from_words(
        lines: List[Tuple[float, List[Tuple]]],
        crop_y1: float,
    ) -> Tuple[Optional[str], int]:
        """Extract exact SKU string & Qty from Meesho Product Details table using column geometry."""
        header_idx: Optional[int] = None
        sku_x0: Optional[float] = None
        size_x0: Optional[float] = None
        qty_x0: Optional[float] = None
        color_x0: Optional[float] = None

        for idx, (mid_y, l_words) in enumerate(lines):
            if mid_y > crop_y1:
                break
            lows = [w[4].strip().lower().rstrip(":.") for w in l_words]
            if "sku" in lows and ("size" in lows or "qty" in lows or "order" in lows or "color" in lows):
                header_idx = idx
                for w in l_words:
                    tok = w[4].strip().lower().rstrip(":.")
                    if tok == "sku" and sku_x0 is None:
                        sku_x0 = w[0]
                    elif tok == "size" and size_x0 is None:
                        size_x0 = w[0]
                    elif tok == "qty" and qty_x0 is None:
                        qty_x0 = w[0]
                    elif tok in ("color", "colour") and color_x0 is None:
                        color_x0 = w[0]
                break

        if header_idx is None:
            return None, 1

        # Determine X boundary separating SKU cell from Size / Qty / Order column
        if size_x0 is None and qty_x0 is None:
            for _, adj_words in lines[max(0, header_idx - 1) : min(len(lines), header_idx + 3)]:
                for w in adj_words:
                    tok = w[4].strip().lower().rstrip(":.")
                    if tok == "size" and size_x0 is None:
                        size_x0 = w[0]
                    elif tok == "qty" and qty_x0 is None:
                        qty_x0 = w[0]
                    elif tok in ("color", "colour") and color_x0 is None:
                        color_x0 = w[0]

        col_right = size_x0 if size_x0 is not None else (qty_x0 if qty_x0 is not None else 240.0)
        sku_min_x = max(0.0, (sku_x0 or 15.0) - 8.0)
        sku_max_x = max(sku_min_x + 40.0, col_right - 4.0)

        sku_parts: List[str] = []
        detected_qty = 1
        for mid_y, l_words in lines[header_idx + 1 : header_idx + 10]:
            if mid_y > crop_y1:
                break
            row_text_low = " ".join(w[4] for w in l_words).lower()
            if "tax invoice" in row_text_low or "original for recipient" in row_text_low or "bill of supply" in row_text_low:
                break

            row_sku_words = [
                w[4].strip()
                for w in l_words
                if w[0] >= sku_min_x and w[2] <= sku_max_x + 12.0 and w[0] < sku_max_x
            ]
            if row_sku_words:
                sku_parts.extend(row_sku_words)

            if qty_x0 is not None and detected_qty == 1:
                q_right = (color_x0 - 2.0) if color_x0 is not None else (qty_x0 + 45.0)
                for w in l_words:
                    if w[0] >= qty_x0 - 12.0 and w[0] < q_right and w[4].strip().isdigit():
                        val = int(w[4].strip())
                        if 1 <= val <= 500:
                            detected_qty = val
                            break

        extracted = " ".join(sku_parts).strip()
        # Reject dummy header text
        if not extracted or extracted.upper() in ("SKU", "SIZE", "QTY", "COLOR", "ORDER NO", "ORDER NO.", "NA", "FREE SIZE"):
            return None, detected_qty
        return extracted, detected_qty

    @staticmethod
    def _extract_flipkart_product_sku_from_words(
        lines: List[Tuple[float, List[Tuple]]],
        max_y: float,
    ) -> Tuple[Optional[str], int]:
        """Extract exact SKU string & Qty from Flipkart/Shopsy SKU table using column X geometry.

        Handles both:
        - Combined 'SKU ID | Description' cell (centered header, pipe '|' separates SKU ID from Description)
        - Separate 'SKU ID' and 'Description' columns (without '|')
        Never pulls wrapped Description words (e.g. 'de Parfum') into SKUs.
        """
        from app.services.picklist.generator import is_valid_sku_candidate

        header_idx: Optional[int] = None
        sku_x0: Optional[float] = None
        desc_x0: Optional[float] = None
        qty_x0: Optional[float] = None
        header_has_pipe = False

        for idx, (mid_y, l_words) in enumerate(lines):
            if mid_y > max_y:
                break
            line_low = " ".join(w[4] for w in l_words).lower()
            if re.search(r"\bsku\s*id\b", line_low) or ("description" in line_low and "qty" in line_low):
                header_idx = idx
                header_has_pipe = "|" in line_low
                for w in l_words:
                    raw_tok = w[4].strip()
                    if "|" in raw_tok:
                        header_has_pipe = True
                    tok = raw_tok.lower().rstrip(":.|")
                    if tok in ("sku", "skuid") and sku_x0 is None:
                        sku_x0 = w[0]
                    elif tok == "description" and desc_x0 is None:
                        desc_x0 = w[0]
                    elif tok == "qty" and qty_x0 is None:
                        qty_x0 = w[0]
                break

        if header_idx is None:
            return None, 1

        # Look ahead at the first data row to check if '|' separates SKU ID and Description
        row_has_pipe = False
        for _, peek_words in lines[header_idx + 1 : header_idx + 4]:
            if any("|" in w[4] for w in peek_words):
                row_has_pipe = True
                break

        is_combined_pipe_cell = header_has_pipe or row_has_pipe
        # Always allow full left edge of SKU column so centered headers never clip left-aligned SKUs
        col_left = 0.0
        if is_combined_pipe_cell:
            col_right = (qty_x0 - 15.0) if qty_x0 is not None else 999.0
        else:
            col_right = (desc_x0 - 3.0) if desc_x0 is not None else ((qty_x0 - 20.0) if qty_x0 is not None else 999.0)

        sku_tokens: List[str] = []
        detected_qty = 1
        pipe_closed_sku = False
        for mid_y, l_words in lines[header_idx + 1 : header_idx + 10]:
            if mid_y > max_y:
                break
            row_text = " ".join(w[4] for w in l_words).strip()
            row_low = row_text.lower()
            if any(stop in row_low for stop in ("not for resale", "printed at", "tax invoice", "gstin", "awb no")):
                break
            if row_text.startswith("OD") or row_text.startswith("FMP"):
                break

            if qty_x0 is not None and detected_qty == 1:
                for w in l_words:
                    if w[0] >= qty_x0 - 15.0 and w[4].strip().isdigit():
                        val = int(w[4].strip())
                        if 1 <= val <= 500:
                            detected_qty = val
                            break

            if pipe_closed_sku:
                # Wrapped description continuation line (e.g. 'Mirage Eau de Parfum - 40') after SKU | Desc line
                continue

            row_sku_words = []
            for w in sorted(l_words, key=lambda x: x[0]):
                tok = w[4].strip()
                if not tok:
                    continue
                if w[0] < col_left or w[0] >= col_right:
                    continue
                if tok == "|":
                    pipe_closed_sku = True
                    break
                if "|" in tok:
                    left_part = tok.split("|", 1)[0].strip()
                    if left_part and not (not row_sku_words and not sku_tokens and re.fullmatch(r"\d{1,2}\.?", left_part)):
                        row_sku_words.append(left_part)
                    pipe_closed_sku = True
                    break
                # Skip pure serial column value like "1" or "1." before the SKU
                if not row_sku_words and not sku_tokens and re.fullmatch(r"\d{1,2}\.?", tok):
                    continue
                row_sku_words.append(tok)

            if row_sku_words:
                # Stop before serial row 2 if multi-item table appears without a separate boundary
                if sku_tokens and re.fullmatch(r"\d{1,2}\.?", row_sku_words[0]):
                    break
                # In split-column layout without pipes, stop before a multi-word wrapped description line once SKU is captured
                if sku_tokens and not is_combined_pipe_cell and desc_x0 is not None and any(w[0] >= desc_x0 - 3.0 for w in l_words):
                    break
                sku_tokens.extend(row_sku_words)

        extracted = " ".join(sku_tokens).strip().strip(":,-#/|.")
        if extracted and is_valid_sku_candidate(extracted):
            return extracted, detected_qty
        return None, detected_qty

    def detect_tax_invoice_separator(
        self,
        page: fitz.Page,
        width: float,
        height: float,
        drawings: Optional[List[Dict[str, Any]]] = None,
        lines: Optional[List[Tuple[float, List[Tuple]]]] = None,
    ) -> float:
        """Dynamically locate the bottom boundary of Meesho shipping label in sub-millisecond time.

        Strictly terminates at the bottom black horizontal border line right below
        the 'TAX INVOICE' / 'Original For Recipient' line of the shipping label (Y ~320-425 pt).
        Guarantees that Product Details (SKU, Size, Qty, Color, Order No) and the TAX INVOICE footer
        line are 100% captured, matching the exact e-cropper reference layout.
        Never bleeds into the lower GST tax invoice table (Y >= 440 pt).
        """
        if drawings is None:
            drawings = page.get_drawings()

        # Fast path using pre-extracted word coordinates (avoids multiple search_for C passes)
        line_bottom_y: Optional[float] = None
        if lines is not None:
            line_bottom_y = self._find_line_y_in_words(
                lines,
                ("original for recipient", "tax invoice", "bill of supply"),
                280.0,
                435.0,
            )

        if line_bottom_y is None and lines is None:
            for phrase in ("Original For Recipient", "TAX INVOICE", "Bill of Supply"):
                try:
                    hits = page.search_for(phrase)
                    valid_hits = [r for r in hits if 280.0 <= r.y0 <= 435.0]
                    if valid_hits:
                        first_hit = min(valid_hits, key=lambda r: r.y0)
                        same_line_rects = [r for r in valid_hits if abs(r.y0 - first_hit.y0) <= 12.0]
                        line_bottom_y = max(r.y1 for r in same_line_rects)
                        break
                except Exception:
                    pass

        if line_bottom_y is not None:
            h_lines_below = []
            for d in drawings:
                if d.get("dashes"):
                    continue
                dr = d.get("rect")
                if dr and dr.height <= 3.5 and dr.width >= 150.0 and line_bottom_y - 2.0 <= dr.y0 <= line_bottom_y + 12.0:
                    h_lines_below.append(dr.y1)
                for item in d.get("items", []):
                    if item[0] == "l":
                        p1, p2 = item[1], item[2]
                        if abs(p1.y - p2.y) <= 2.0 and abs(p1.x - p2.x) >= 150.0 and line_bottom_y - 2.0 <= p1.y <= line_bottom_y + 12.0:
                            h_lines_below.append((p1.y + p2.y) / 2.0)
                    elif item[0] == "re":
                        r = item[1]
                        if r.height <= 3.5 and r.width >= 150.0 and line_bottom_y - 2.0 <= r.y0 <= line_bottom_y + 12.0:
                            h_lines_below.append(r.y1)

            if h_lines_below:
                return round(min(435.0, max(h_lines_below) + 2.5), 2)
            return round(min(435.0, line_bottom_y + 4.5), 2)

        # Step 2: Secondary Search - Look for 'Product Details' / 'Order No' table
        pd_y: Optional[float] = None
        if lines is not None:
            pd_y = self._find_line_y_in_words(
                lines,
                ("product details", "order no", "free size", "one size", "color"),
                260.0,
                410.0,
            )
        else:
            for phrase in ("Product Details", "Order No.", "Order No", "Free Size", "One Size", "Color"):
                try:
                    hits = page.search_for(phrase)
                    valid_hits = [r for r in hits if 260.0 <= r.y0 <= 410.0]
                    if valid_hits:
                        pd_y = min(valid_hits, key=lambda r: r.y0).y1
                        break
                except Exception:
                    pass

        if pd_y is not None:
            table_bot_lines = []
            for d in drawings:
                if d.get("dashes"):
                    continue
                dr = d.get("rect")
                if dr and dr.height <= 3.5 and dr.width >= 150.0 and pd_y + 20.0 <= dr.y0 <= 435.0:
                    table_bot_lines.append(dr.y1)
                for item in d.get("items", []):
                    if item[0] == "l":
                        p1, p2 = item[1], item[2]
                        if abs(p1.y - p2.y) <= 2.0 and abs(p1.x - p2.x) >= 150.0 and pd_y + 20.0 <= p1.y <= 435.0:
                            table_bot_lines.append((p1.y + p2.y) / 2.0)
                    elif item[0] == "re":
                        r = item[1]
                        if r.height <= 3.5 and r.width >= 150.0 and pd_y + 20.0 <= r.y0 <= 435.0:
                            table_bot_lines.append(r.y1)

            if table_bot_lines:
                return round(min(435.0, max(table_bot_lines) + 2.5), 2)
            return round(min(435.0, pd_y + 68.0), 2)

        # Step 3: Default fallback
        return MEESHO_DEFAULT_CROP_Y1

    def detect_meesho_label_rect(
        self,
        page: fitz.Page,
        width: float,
        height: float,
        drawings: Optional[List[Dict[str, Any]]] = None,
        lines: Optional[List[Tuple[float, List[Tuple]]]] = None,
    ) -> fitz.Rect:
        """Dynamically detect the exact 4-sided bounding rectangle of Meesho shipping label.

        Guarantees the top horizontal outer black border line is 100% captured,
        along with the left, right, and bottom borders including the full Product Details table
        and the TAX INVOICE footer line.
        """
        if drawings is None:
            drawings = page.get_drawings()

        # Step 1: Detect bottom boundary (where Tax Invoice begins) reusing drawings & lines
        crop_y1 = self.detect_tax_invoice_separator(
            page, width, height, drawings=drawings, lines=lines
        )

        # Step 2: Detect top horizontal border line and side borders from vector drawings
        top_lines = []
        left_lines = []
        right_lines = []

        for d in drawings:
            if d.get("dashes"):
                continue
            dr = d.get("rect")
            if dr:
                # Top horizontal line / border
                if dr.height <= 4.0 and dr.width >= 70.0 and 0.0 <= dr.y0 <= 35.0:
                    top_lines.append(dr.y0)
                # Black filled banner at top right (Prepaid: Do not collect cash / Check payable amount)
                elif dr.height >= 8.0 and dr.width >= 70.0 and 0.0 <= dr.y0 <= 35.0:
                    top_lines.append(dr.y0)
                # Vertical side borders
                elif dr.width <= 4.0 and dr.height >= 120.0 and dr.y0 <= 35.0:
                    if dr.x0 < 35.0:
                        left_lines.append(dr.x0)
                    elif dr.x1 >= 540.0:
                        right_lines.append(dr.x1)

            for item in d.get("items", []):
                if item[0] == "l":
                    p1, p2 = item[1], item[2]
                    # Solid horizontal line near top
                    if abs(p1.y - p2.y) <= 2.0 and abs(p1.x - p2.x) >= 70.0 and 0.0 <= p1.y <= 35.0:
                        top_lines.append((p1.y + p2.y) / 2.0)
                    # Vertical border lines
                    elif abs(p1.x - p2.x) <= 2.0 and abs(p1.y - p2.y) >= 120.0 and min(p1.y, p2.y) <= 35.0:
                        lx = (p1.x + p2.x) / 2.0
                        if lx < 35.0:
                            left_lines.append(lx)
                        elif lx >= 540.0:
                            right_lines.append(lx)
                elif item[0] == "re":
                    r = item[1]
                    if r.height <= 4.0 and r.width >= 70.0 and 0.0 <= r.y0 <= 35.0:
                        top_lines.append(r.y0)
                    elif r.height >= 8.0 and r.width >= 70.0 and 0.0 <= r.y0 <= 35.0:
                        top_lines.append(r.y0)
                    elif r.width <= 4.0 and r.height >= 120.0 and r.y0 <= 35.0:
                        if r.x0 < 35.0:
                            left_lines.append(r.x0)
                        elif r.x1 >= 540.0:
                            right_lines.append(r.x1)

        # Step 3: Compute top y0 with safe 4.5 pt breathing room above the line
        if top_lines:
            box_y0 = max(0.0, min(top_lines) - 4.5)
        elif lines is not None:
            valid_top_y = [
                min(w[1] for w in lw)
                for mid_y, lw in lines
                if mid_y < 45.0
                and any(
                    kw in " ".join(w[4] for w in lw).lower()
                    for kw in ("customer address", "deliver to", "prepaid", "do not collect", "payable amount", "cash on delivery", "pickup")
                )
            ]
            box_y0 = max(0.0, min(valid_top_y) - 15.0) if valid_top_y else MEESHO_CROP_Y0
        else:
            # Fallback based on text search
            hits = []
            for kw in ("Customer Address", "CustomerAddress", "Deliver to:", "Prepaid", "Do not collect", "payable amount", "Cash on delivery", "Pickup"):
                hits.extend(page.search_for(kw))
            valid_top_hits = [h for h in hits if h.y0 < 45.0]
            if valid_top_hits:
                first_text_y = min(h.y0 for h in valid_top_hits)
                box_y0 = max(0.0, first_text_y - 15.0)
            else:
                box_y0 = MEESHO_CROP_Y0

        # Step 4: Compute left x0 and right x1
        box_x0 = max(0.0, min(left_lines) - 3.5) if left_lines else MEESHO_CROP_X0
        box_x1 = min(width, max(right_lines) + 3.5) if right_lines else MEESHO_CROP_X1

        # Double check bottom horizontal line near crop_y1
        for d in drawings:
            if d.get("dashes"):
                continue
            dr = d.get("rect")
            if dr and dr.height <= 3.5 and dr.width >= 150.0 and abs(dr.y0 - crop_y1) <= 6.0:
                crop_y1 = max(crop_y1, dr.y1 + 2.5)
            for item in d.get("items", []):
                if item[0] == "l":
                    p1, p2 = item[1], item[2]
                    if abs(p1.y - p2.y) <= 2.0 and abs(p1.x - p2.x) >= 150.0 and abs(p1.y - crop_y1) <= 6.0:
                        crop_y1 = max(crop_y1, ((p1.y + p2.y) / 2.0) + 2.5)

        return fitz.Rect(round(box_x0, 2), round(box_y0, 2), round(box_x1, 2), round(crop_y1, 2))

    def is_flipkart_label(self, header_text: str, full_text: str = "") -> bool:
        """Detect if page text corresponds to a genuine Flipkart or Shopsy shipping label."""
        combined = f"{header_text} {full_text}".lower()
        if not combined.strip():
            return False

        # Shipping label specific signals for genuine Flipkart / Shopsy labels
        if "not for resale" in combined:
            return True
        if "ordered through" in combined and ("shopsy" in combined or "flipkart" in combined):
            return True
        if re.search(r"\b(fmpp\s*\d{8,16}|fmpc\s*\d{8,16})\b", combined):
            return True
        if re.search(r"\bod\d{16,22}\b", combined) and (
            "shopsy" in combined or "flipkart" in combined
        ):
            return True

        return False

    def detect_flipkart_label_rect(
        self,
        page: fitz.Page,
        width: float,
        height: float,
        drawings: Optional[List[Dict[str, Any]]] = None,
        lines: Optional[List[Tuple[float, List[Tuple]]]] = None,
    ) -> fitz.Rect:
        """Detect exact bounding rectangle of Flipkart/Shopsy shipping label box.

        Flipkart shipping labels are portrait boxes centered horizontally on the upper
        half of an A4 page (X: ~188-407 pt, Y: ~22-402 pt). Below it is a gap,
        a horizontal dashed line, and the GST Tax Invoice.

        The crop strictly includes the full outer solid black rectangle border on all 4 sides,
        including the bottom border enclosing 'Not for resale', and strictly excludes the dashed line and tax invoice.
        """
        # Handle pre-cropped thermal Flipkart labels cleanly without A4 coordinates
        if width <= 380.0 and height <= 600.0:
            return fitz.Rect(0.0, 0.0, width, height)

        if drawings is None:
            drawings = page.get_drawings()

        def _search(kw: str) -> List[fitz.Rect]:
            if lines is not None:
                return self._search_phrase_rects_in_lines(lines, kw)
            return page.search_for(kw)

        # Step 1: Detect horizontal dashed line & Tax Invoice ceiling
        inv_ceiling_candidates = []
        for kw in ("Invoice No", "Tax Invoice", "NUBBPJ", "GSTIN", "PAN:", "Sold By"):
            for h in _search(kw):
                if height * 0.35 <= h.y0 <= height * 0.65:
                    inv_ceiling_candidates.append(h.y0)

        for d in drawings:
            is_dashed = bool(d.get("dashes"))
            dr = d.get("rect")
            if is_dashed and dr and dr.y0 >= height * 0.35 and dr.width >= 60.0:
                inv_ceiling_candidates.append(dr.y0)
            for item in d.get("items", []):
                if item[0] == "l" and is_dashed:
                    p1, p2 = item[1], item[2]
                    if abs(p1.y - p2.y) <= 2.0 and p1.y >= height * 0.35:
                        inv_ceiling_candidates.append((p1.y + p2.y) / 2.0)

        ceiling_y = min(inv_ceiling_candidates) if inv_ceiling_candidates else (height * 0.52)

        # Step 2: Text anchors for reliable label bounding
        bottom_text_hits = (
            _search("Not for resale")
            or _search("Printed at")
            or _search("resale")
        )
        nfr_y1 = None
        if bottom_text_hits:
            valid_bot = [h.y1 for h in bottom_text_hits if height * 0.30 <= h.y1 <= height * 0.55]
            if valid_bot:
                nfr_y1 = max(valid_bot)

        top_candidates = []
        for kw in ("E-Kart Logistics", "EKART", "SURFACE", "STD", "Ordered through"):
            for h in _search(kw):
                if h.y0 < height * 0.20 and 160.0 <= h.x0 <= 430.0:
                    top_candidates.append(h.y0)
        top_text_y = min(top_candidates) if top_candidates else 28.0

        # Maximum allowed bottom boundary before the dashed line / invoice
        max_allowed_bot_y = min(ceiling_y - 3.5, (nfr_y1 + 14.0) if nfr_y1 else 408.0)

        # Step 3: Locate exact outer border lines from vector drawings
        h_lines_top = []
        h_lines_bot = []
        v_lines_x = []

        for d in drawings:
            if d.get("dashes"):
                continue
            dr = d.get("rect")
            if dr:
                # Vertical side borders
                if dr.width <= 3.5 and dr.height >= 180.0 and dr.y0 < 60.0 and 160.0 <= dr.x0 <= 430.0:
                    v_lines_x.append(dr.x0)
                    if dr.y1 <= max_allowed_bot_y:
                        h_lines_bot.append(dr.y1)
                # Top horizontal border
                elif dr.height <= 3.5 and dr.width >= 160.0 and dr.y0 < top_text_y + 2.0 and dr.y0 >= top_text_y - 25.0:
                    h_lines_top.append(dr.y0)
                # Bottom horizontal border (enclosing the 'Not for resale' box)
                elif dr.height <= 3.5 and dr.width >= 160.0:
                    if (nfr_y1 and nfr_y1 - 2.0 <= dr.y1 <= max_allowed_bot_y) or (not nfr_y1 and 370.0 <= dr.y1 <= max_allowed_bot_y):
                        h_lines_bot.append(dr.y1)

            for item in d.get("items", []):
                if item[0] == "l":
                    p1, p2 = item[1], item[2]
                    # Long vertical border lines
                    if abs(p1.x - p2.x) <= 2.0 and abs(p1.y - p2.y) >= 180.0:
                        min_y = min(p1.y, p2.y)
                        max_y = max(p1.y, p2.y)
                        if min_y < 60.0 and 160.0 <= p1.x <= 430.0:
                            v_lines_x.append(p1.x)
                            if max_y <= max_allowed_bot_y:
                                h_lines_bot.append(max_y)
                    # Solid horizontal border lines
                    elif abs(p1.y - p2.y) <= 2.0 and abs(p1.x - p2.x) >= 160.0:
                        ly = min(p1.y, p2.y)
                        if ly < top_text_y + 2.0 and ly >= top_text_y - 25.0:
                            h_lines_top.append(ly)
                        elif (nfr_y1 and nfr_y1 - 2.0 <= ly <= max_allowed_bot_y) or (not nfr_y1 and 370.0 <= ly <= max_allowed_bot_y):
                            h_lines_bot.append(ly)
                elif item[0] == "re":
                    r = item[1]
                    if r.width <= 3.5 and r.height >= 180.0 and r.y0 < 60.0 and 160.0 <= r.x0 <= 430.0:
                        v_lines_x.append(r.x0)
                        if r.y1 <= max_allowed_bot_y:
                            h_lines_bot.append(r.y1)
                    elif r.height <= 3.5 and r.width >= 160.0:
                        if r.y0 < top_text_y + 2.0 and r.y0 >= top_text_y - 25.0:
                            h_lines_top.append(r.y0)
                        elif (nfr_y1 and nfr_y1 - 2.0 <= r.y1 <= max_allowed_bot_y) or (not nfr_y1 and 370.0 <= r.y1 <= max_allowed_bot_y):
                            h_lines_bot.append(r.y1)

        # Step 4: Compute outer box coordinates
        box_y0 = min(h_lines_top) if h_lines_top else (top_text_y - 6.0)
        if h_lines_bot:
            box_y1 = max(h_lines_bot)
        elif nfr_y1:
            box_y1 = nfr_y1 + 8.5
        else:
            box_y1 = 400.0

        if len(v_lines_x) >= 2:
            box_x0 = min(v_lines_x)
            box_x1 = max(v_lines_x)
        else:
            box_x0 = 187.0
            box_x1 = 407.5

        # Step 5: Safe Margins
        crop_x0 = max(0.0, round(box_x0 - 1.5, 2))
        crop_y0 = max(0.0, round(box_y0 - 1.5, 2))
        crop_x1 = min(width, round(box_x1 + 1.5, 2))

        # Bottom border: add +1.5 pt stroke allowance to ensure the bottom horizontal line is 100% visible
        crop_y1 = round(min(box_y1 + 1.5, ceiling_y - 3.5), 2)
        if nfr_y1 and crop_y1 < nfr_y1 + 7.5:
            crop_y1 = round(min(nfr_y1 + 8.5, ceiling_y - 3.5), 2)

        return fitz.Rect(crop_x0, crop_y0, crop_x1, crop_y1)

    def is_snapdeal_label(self, header_text: str, full_text: str = "") -> bool:
        """Detect if page text corresponds to a genuine Snapdeal invoice-packslip or shipping label."""
        combined = f"{header_text} {full_text}".lower()
        if not combined.strip():
            return False

        # If it has standard Meesho delivery/return indicators, it is Meesho - NOT Snapdeal
        if "customer address" in combined and ("if undelivered" in combined or "return to" in combined or "meesho" in combined):
            return False

        if "snapdeal" in combined:
            return True
        if re.search(r"\bslp\d{8,16}\b", combined, re.I):
            return True
        return False

    def is_amazon_label(self, header_text: str, full_text: str = "") -> bool:
        """Detect if page text corresponds to an Amazon India shipping label."""
        combined = f"{header_text} {full_text}".lower()
        if not combined.strip():
            return False
        if "meesho" in combined or "flipkart" in combined or "snapdeal" in combined:
            return False
        if re.search(r"\b(amazon\.in|amazon\s+shipping|amazon\s+transportation|easy\s*ship|ats\s*pl|tba\d{10,16})\b", combined, re.I):
            return True
        return False

    def is_myntra_label(self, header_text: str, full_text: str = "") -> bool:
        """Detect if page text corresponds to a Myntra shipping label."""
        combined = f"{header_text} {full_text}".lower()
        if not combined.strip():
            return False
        if "meesho" in combined or "flipkart" in combined or "snapdeal" in combined:
            return False
        if re.search(r"\b(myntra\.com|myntra\s+jabong|myntra\s+logistics|ordered\s+on\s+myntra|myntra)\b", combined, re.I):
            return True
        return False

    def detect_snapdeal_label_rect(
        self,
        page: fitz.Page,
        width: float,
        height: float,
        drawings: Optional[List[Dict[str, Any]]] = None,
        lines: Optional[List[Tuple[float, List[Tuple]]]] = None,
    ) -> fitz.Rect:
        """Detect exact bounding rectangle of Snapdeal shipping label box."""
        if drawings is None:
            drawings = page.get_drawings()

        # Case 1: Pre-cropped or thermal sized page (width <= 360 pt, height <= 600 pt)
        if width <= 360.0 and height <= 600.0:
            for d in drawings:
                dr = d.get("rect")
                if dr and dr.width >= width * 0.75 and dr.height >= height * 0.75:
                    return fitz.Rect(
                        round(max(0.0, dr.x0 - 0.75), 2),
                        round(max(0.0, dr.y0 - 0.75), 2),
                        round(min(width, dr.x1 + 0.75), 2),
                        round(min(height, dr.y1 + 0.75), 2),
                    )
            return fitz.Rect(0, 0, width, height)

        def _search(kw: str) -> List[fitz.Rect]:
            if lines is not None:
                return self._search_phrase_rects_in_lines(lines, kw)
            return page.search_for(kw)

        # Case 2: Multi-section / A4 page
        # Step 1. Locate primary text anchor of the shipping label
        deliv_hits = _search("DELIVERY ADDRESS") or _search("DELIVERYADDRESS")
        if not deliv_hits:
            deliv_hits = _search("AMOUNT ALREADY PAID") or _search("DELHIVERY") or _search("SELLER ADDRESS")
        deliv_hit = deliv_hits[0] if deliv_hits else fitz.Rect(18.0, 100.0, 150.0, 120.0)
        deliv_y0 = deliv_hit.y0

        # Step 2. Locate where the Tax Invoice table starts on the right
        tax_invoice_kws = (
            "TAX INVOICE",
            "INVOICE NUMBER",
            "BUYER",
            "ORIGINAL FOR RECIPIENT",
            "ITEM DESCRIPTION",
            "TAXABLE VALUE",
        )
        inv_hits = []
        for kw in tax_invoice_kws:
            for h in _search(kw):
                if h.x0 > deliv_hit.x0 + 80.0:
                    inv_hits.append(h)

        if inv_hits:
            invoice_start_x = min(h.x0 for h in inv_hits)
        else:
            invoice_start_x = width * 0.55

        # Step 3. Locate text bounds strictly INSIDE the shipping label
        top_text_hits = (
            _search("DELHIVERY")
            or _search("SHADOWFAX")
            or _search("XPRESSBEES")
            or _search("PREPAID")
            or _search("TOTAL ITEMS")
        )
        valid_top = [h for h in top_text_hits if h.x0 < invoice_start_x - 15.0 and h.y0 < deliv_y0]
        top_text_y0 = min(h.y0 for h in valid_top) if valid_top else max(10.0, deliv_y0 - 90.0)

        bot_text_hits = (
            _search("assistance")
            or _search("Snapdeal App")
            or _search("My Orders")
            or _search("lucky draws")
            or _search("Prize Scheme")
            or _search("SELLER GSTIN")
        )
        valid_bot = [h for h in bot_text_hits if h.x0 < invoice_start_x - 15.0 and h.y1 > deliv_y0]
        bot_text_y1 = max(h.y1 for h in valid_bot) if valid_bot else (deliv_y0 + 325.0)

        internal_right_hits = []
        for kw in ("TOTAL ITEMS", "QUANTITY", "BLR/RDD", "assistance", "draws", "AMOUNT ALREADY PAID", "CASH TO BE COLLECTED", "PKD:"):
            for h in _search(kw):
                if h.x0 < invoice_start_x - 15.0 and h.x1 < invoice_start_x - 5.0:
                    internal_right_hits.append(h)
        known_right_x1 = max(h.x1 for h in internal_right_hits) if internal_right_hits else (deliv_hit.x1 + 90.0)

        # Step 4. Detect dashed fold/cut line so we strictly stay to the left of it
        dashed_x_candidates = []
        for d in drawings:
            is_dashed = bool(d.get("dashes"))
            dr = d.get("rect")
            if is_dashed:
                if dr and 210.0 <= dr.x0 < invoice_start_x:
                    dashed_x_candidates.append(dr.x0)
                for item in d.get("items", []):
                    if item[0] == "l":
                        p1, p2 = item[1], item[2]
                        if 210.0 <= p1.x < invoice_start_x:
                            dashed_x_candidates.append((p1.x + p2.x) / 2.0)

        if dashed_x_candidates:
            dashed_line_x = min(dashed_x_candidates)
        else:
            dashed_line_x = invoice_start_x - 18.0

        # Maximum allowed right crop boundary: strictly 4.0 pt before the dashed line
        max_allowed_x1 = min(invoice_start_x - 10.0, dashed_line_x - 4.0)

        # Step 5. Identify the solid outer rectangle border lines from vector drawings
        h_table_lines: List[Tuple[float, float, float]] = []  # (x0, y, x1)
        v_left_lines: List[float] = []
        v_right_lines: List[float] = []
        v_line_y_ranges: List[Tuple[float, float]] = []
        outer_boxes: List[fitz.Rect] = []

        for d in drawings:
            # Strictly ignore any dashed lines (e.g. the vertical dashed fold/cut line)
            if d.get("dashes"):
                continue

            dr = d.get("rect")
            if dr:
                # Full outer bounding box if drawn as a single rectangle
                if (
                    180.0 <= dr.width <= 290.0
                    and 340.0 <= dr.height <= 480.0
                    and dr.x0 < 60.0
                    and dr.x1 <= max_allowed_x1 + 1.0
                ):
                    outer_boxes.append(dr)

                # Thin horizontal line / rectangle
                if dr.height <= 3.5 and dr.width >= 150.0:
                    if (
                        dr.x0 < 60.0
                        and dr.x1 <= max_allowed_x1 + 1.0
                        and (top_text_y0 - 30.0 <= dr.y0 <= bot_text_y1 + 30.0)
                    ):
                        h_table_lines.append((dr.x0, (dr.y0 + dr.y1) / 2.0, dr.x1))

                # Thin vertical line / rectangle
                elif dr.width <= 3.5 and dr.height >= 80.0:
                    if dr.y1 >= top_text_y0 - 15.0 and dr.y0 <= bot_text_y1 + 15.0:
                        if dr.x0 < 60.0:
                            v_left_lines.append(dr.x0)
                            v_line_y_ranges.append((dr.y0, dr.y1))
                        elif 210.0 <= dr.x1 <= max_allowed_x1 + 1.0:
                            v_right_lines.append(dr.x1)
                            v_line_y_ranges.append((dr.y0, dr.y1))

            for item in d.get("items", []):
                if item[0] == "l":
                    p1, p2 = item[1], item[2]
                    # Solid horizontal line
                    if abs(p1.y - p2.y) <= 2.0:
                        lx0 = min(p1.x, p2.x)
                        lx1 = max(p1.x, p2.x)
                        ly = (p1.y + p2.y) / 2.0
                        if (
                            (lx1 - lx0) >= 150.0
                            and lx0 < 60.0
                            and lx1 <= max_allowed_x1 + 1.0
                            and (top_text_y0 - 30.0 <= ly <= bot_text_y1 + 30.0)
                        ):
                            h_table_lines.append((lx0, ly, lx1))
                    # Solid vertical line
                    elif abs(p1.x - p2.x) <= 2.0:
                        lx = (p1.x + p2.x) / 2.0
                        ly0 = min(p1.y, p2.y)
                        ly1 = max(p1.y, p2.y)
                        if (ly1 - ly0) >= 80.0 and (ly1 >= top_text_y0 - 15.0 and ly0 <= bot_text_y1 + 15.0):
                            if lx < 60.0:
                                v_left_lines.append(lx)
                                v_line_y_ranges.append((ly0, ly1))
                            elif 210.0 <= lx <= max_allowed_x1 + 1.0:
                                v_right_lines.append(lx)
                                v_line_y_ranges.append((ly0, ly1))
                elif item[0] == "re":
                    r = item[1]
                    if 180.0 <= r.width <= 290.0 and 340.0 <= r.height <= 480.0 and r.x0 < 60.0 and r.x1 <= max_allowed_x1 + 1.0:
                        outer_boxes.append(r)
                    elif r.height <= 3.5 and r.width >= 150.0:
                        if r.x0 < 60.0 and r.x1 <= max_allowed_x1 + 1.0 and (top_text_y0 - 30.0 <= r.y0 <= bot_text_y1 + 30.0):
                            h_table_lines.append((r.x0, (r.y0 + r.y1) / 2.0, r.x1))
                    elif r.width <= 3.5 and r.height >= 80.0:
                        if r.y1 >= top_text_y0 - 15.0 and r.y0 <= bot_text_y1 + 15.0:
                            if r.x0 < 60.0:
                                v_left_lines.append(r.x0)
                                v_line_y_ranges.append((r.y0, r.y1))
                            elif 210.0 <= r.x1 <= max_allowed_x1 + 1.0:
                                v_right_lines.append(r.x1)
                                v_line_y_ranges.append((r.y0, r.y1))

        # Step 6. Determine exact coordinates of the outer black rectangular border
        all_right_candidates = []
        if outer_boxes:
            all_right_candidates.extend(b.x1 for b in outer_boxes)
        if v_right_lines:
            all_right_candidates.extend(v_right_lines)
        if h_table_lines:
            all_right_candidates.extend(l[2] for l in h_table_lines)
        if known_right_x1:
            all_right_candidates.append(known_right_x1 + 5.0)

        valid_rights = [r for r in all_right_candidates if r <= max_allowed_x1]
        box_x1 = max(valid_rights) if valid_rights else max(all_right_candidates)

        if outer_boxes:
            best_box = max(outer_boxes, key=lambda b: b.width * b.height)
            box_x0 = best_box.x0
            box_y0 = best_box.y0
            box_y1 = best_box.y1
        elif h_table_lines:
            box_x0 = min(l[0] for l in h_table_lines)
            box_y0 = min(l[1] for l in h_table_lines)
            box_y1 = max(l[1] for l in h_table_lines)
            if v_left_lines:
                box_x0 = min(box_x0, min(v_left_lines))
            if v_line_y_ranges:
                box_y0 = min(box_y0, min(r[0] for r in v_line_y_ranges))
                box_y1 = max(box_y1, max(r[1] for r in v_line_y_ranges))
        else:
            box_x0 = max(0.0, deliv_hit.x0 - 2.5)
            box_y0 = max(0.0, top_text_y0 - 4.0)
            box_y1 = min(height, bot_text_y1 + 4.0)

        # Check for top solid fill (black PREPAID banner) which aligns with top border
        for d in drawings:
            dr = d.get("rect")
            if dr and d.get("fill") and dr.x0 < 60.0 and dr.x1 <= box_x1 + 5.0:
                if abs(dr.y0 - box_y0) <= 20.0:
                    box_y0 = min(box_y0, dr.y0)

        # Content protection: ensure no label text or barcode is clipped
        if box_y0 > top_text_y0 - 1.0:
            box_y0 = max(0.0, top_text_y0 - 3.5)
        if box_y1 < bot_text_y1 + 1.0:
            box_y1 = min(height, bot_text_y1 + 3.5)
        if box_x0 > deliv_hit.x0 - 1.0:
            box_x0 = max(0.0, deliv_hit.x0 - 2.5)
        if box_x1 < known_right_x1 + 4.0:
            box_x1 = known_right_x1 + 5.0

        # Step 7. Crop bounds calculation:
        # Give right side +3.5 pt expansion so the black vertical border line is 100% visible and complete!
        crop_x0 = max(0.0, round(box_x0 - 0.75, 2))
        crop_y0 = max(0.0, round(box_y0 - 0.75, 2))
        crop_x1 = round(min(box_x1 + 3.5, max_allowed_x1), 2)
        crop_y1 = min(height, round(box_y1 + 0.75, 2))

        return fitz.Rect(crop_x0, crop_y0, crop_x1, crop_y1)

    def extract_snapdeal_product_details(
        self, page: fitz.Page, clip_rect: fitz.Rect
    ) -> Tuple[Optional[str], int]:
        """Geometrically extract the Snapdeal Seller SKU (from PRODUCT NAME or SUBORDER CODE cell) and quantity.

        Strictly isolates the PRODUCT NAME / SUBORDER CODE table cell above CASH TO BE COLLECTED /
        AMOUNT ALREADY PAID / SELLER ADDRESS and strictly left of the QUANTITY column, preventing COD amounts
        (e.g. 229.0) or PDF stream reordering from corrupting SKU extraction.
        """
        from app.services.picklist.generator import select_snapdeal_sku_from_lines

        search_clip = fitz.Rect(
            max(0.0, clip_rect.x0 - 5.0),
            max(0.0, clip_rect.y0 - 5.0),
            min(page.rect.width, clip_rect.x1 + 5.0),
            min(page.rect.height, clip_rect.y1 + 5.0),
        )

        pn_hits = (
            page.search_for("PRODUCT NAME", clip=search_clip)
            or page.search_for("PRODUCTNAME", clip=search_clip)
            or page.search_for("SUBORDER CODE", clip=search_clip)
            or page.search_for("SUBORDERCODE", clip=search_clip)
            or page.search_for("SUB ORDER CODE", clip=search_clip)
        )
        if not pn_hits:
            return None, 1

        pn_rect = min(pn_hits, key=lambda r: r.y0)

        # Find bottom boundary of the PRODUCT NAME row (strictly above COD/Prepaid banner & Seller section)
        bot_hits = []
        for marker in (
            "CASH TO BE COLLECTED",
            "AMOUNT ALREADY PAID",
            "COLLECT CASH",
            "CASH TO COLLECT",
            "AMOUNT TO BE COLLECTED",
            "SELLER ADDRESS",
            "Snapdeal Reference",
            "SELLER GSTIN",
            "Need Help",
        ):
            for h in page.search_for(marker, clip=search_clip):
                if h.y0 > pn_rect.y1 + 1.0:
                    bot_hits.append(h)

        if bot_hits:
            bot_y = min(h.y0 for h in bot_hits) - 1.5
        else:
            bot_y = min(search_clip.y1, pn_rect.y1 + 85.0)

        if bot_y <= pn_rect.y1 + 4.0:
            bot_y = min(search_clip.y1, pn_rect.y1 + 85.0)

        # Find QUANTITY header to isolate the left PRODUCT NAME column from the right QUANTITY column
        qty_hits = [
            q
            for q in (page.search_for("QUANTITY", clip=search_clip) or page.search_for("QTY", clip=search_clip))
            if abs(q.y0 - pn_rect.y0) <= 20.0 and q.x0 > pn_rect.x1 - 5.0
        ]

        col_split_x = search_clip.x1
        if qty_hits:
            qty_rect = min(qty_hits, key=lambda r: r.x0)
            col_split_x = qty_rect.x0 - 4.0

            # Refine split using vertical table divider line between PRODUCT NAME and QUANTITY if drawn
            for d in page.get_drawings():
                if d.get("dashes"):
                    continue
                for item in d.get("items", []):
                    if item[0] == "l":
                        p1, p2 = item[1], item[2]
                        if abs(p1.x - p2.x) <= 2.0 and pn_rect.x1 - 5.0 <= p1.x <= qty_rect.x0 + 2.0:
                            vy0, vy1 = min(p1.y, p2.y), max(p1.y, p2.y)
                            if vy0 <= pn_rect.y1 + 5.0 and vy1 >= pn_rect.y1 + 10.0:
                                col_split_x = ((p1.x + p2.x) / 2.0) - 1.0
                                break

        prod_cell_rect = fitz.Rect(search_clip.x0, pn_rect.y1 + 0.5, col_split_x, bot_y)
        words = page.get_text("words", clip=prod_cell_rect) or []

        # Keep words whose visual center lies strictly inside the PRODUCT NAME cell
        cell_words = [
            w
            for w in words
            if (w[0] + w[2]) / 2.0 < col_split_x and pn_rect.y1 < (w[1] + w[3]) / 2.0 < bot_y
        ]
        cell_words.sort(key=lambda w: ((w[1] + w[3]) / 2.0, w[0]))

        visual_lines: List[str] = []
        current_line_words: List[Tuple] = []
        current_mid_y: Optional[float] = None

        for w in cell_words:
            mid_y = (w[1] + w[3]) / 2.0
            if current_mid_y is None or abs(mid_y - current_mid_y) <= 4.5:
                current_line_words.append(w)
                if current_mid_y is None:
                    current_mid_y = mid_y
            else:
                current_line_words.sort(key=lambda x: x[0])
                line_str = " ".join(x[4] for x in current_line_words).strip()
                if line_str:
                    visual_lines.append(line_str)
                current_line_words = [w]
                current_mid_y = mid_y

        if current_line_words:
            current_line_words.sort(key=lambda x: x[0])
            line_str = " ".join(x[4] for x in current_line_words).strip()
            if line_str:
                visual_lines.append(line_str)

        detected_qty = 1
        if qty_hits and col_split_x < search_clip.x1 - 5.0:
            qty_cell_rect = fitz.Rect(col_split_x, pn_rect.y1 + 0.5, search_clip.x1, bot_y)
            qty_text = page.get_text("text", clip=qty_cell_rect, sort=True)
            for tok in qty_text.split():
                if tok.isdigit():
                    val = int(tok)
                    if 1 <= val <= 99:
                        detected_qty = val
                        break

        chosen_sku = select_snapdeal_sku_from_lines(visual_lines)
        return chosen_sku, detected_qty

    def inspect_page(self, page: fitz.Page, page_index: int) -> PageInspectionResult:
        """Inspect geometry and text distribution on a PDF page in sub-millisecond time."""
        rect = page.rect
        width = rect.width
        height = rect.height
        rotation = page.rotation

        is_thermal_size = (
            abs(width - THERMAL_WIDTH_PT) <= DIMENSION_TOLERANCE_PT
            and abs(height - THERMAL_HEIGHT_PT) <= DIMENSION_TOLERANCE_PT
        )
        is_meesho_a4 = (
            abs(width - 595.0) <= 25.0
            and abs(height - 842.0) <= 25.0
        )

        # Single fast C-level word pass covers header detection, separator coordinates, reading-order text, AND Meesho geometric SKU extraction
        all_words = page.get_text("words")
        if not all_words:
            # Optional OCR fallback ONLY when normal PDF text extraction yields zero words (scanned raster label)
            try:
                from app.core.config import get_settings
                if get_settings().ENABLE_OCR_FALLBACK:
                    import io
                    import pytesseract
                    from PIL import Image
                    pix = page.get_pixmap(dpi=150)
                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    ocr_text = pytesseract.image_to_string(img) or ""
                    if ocr_text.strip():
                        all_words = [
                            (0.0, float(i * 12), width, float(i * 12 + 10), tok, i, 0, j)
                            for i, ln in enumerate(ocr_text.splitlines())
                            for j, tok in enumerate(ln.split())
                        ]
            except Exception:
                pass

        visual_lines = self._group_words_into_lines(all_words)
        full_page_text = "\n".join(" ".join(w[4] for w in lw) for _, lw in visual_lines).strip()
        top_header_text = "\n".join(" ".join(w[4] for w in lw) for mid_y, lw in visual_lines if mid_y <= 185.0).strip()

        # Step 0a: Check if page is Flipkart / Shopsy Shipping Label
        if self.is_flipkart_label(top_header_text, full_page_text):
            fk_rect = self.detect_flipkart_label_rect(page, width, height, lines=visual_lines)
            label_text = self._text_from_lines_in_rect(visual_lines, fk_rect)
            if not label_text or len(label_text) < 30:
                label_text = self._text_from_lines_in_rect(visual_lines, fitz.Rect(0, 0, width, height * 0.52)) or full_page_text
            fk_sku, fk_qty = self._extract_flipkart_product_sku_from_words(
                visual_lines,
                max_y=min(height * 0.56, fk_rect.y1 + 35.0),
            )
            inv_rect = fitz.Rect(0, fk_rect.y1, width, height)
            inv_text = self._text_from_lines_in_rect(visual_lines, inv_rect)
            return PageInspectionResult(
                page_number=page_index + 1,
                width=width,
                height=height,
                rotation=rotation,
                layout_type="split_label_invoice",
                label_rect=fk_rect,
                invoice_rect=inv_rect,
                is_safe_to_crop=True,
                is_flagged_for_review=False,
                full_text=label_text,
                top_half_text=label_text,
                bottom_half_text=inv_text,
                text_blocks=[],
                marketplace="Flipkart",
                extracted_sku=fk_sku,
                extracted_qty=fk_qty,
            )

        # Step 0b: Check if page is Snapdeal Shipping Label & Packslip
        if self.is_snapdeal_label(top_header_text, full_page_text):
            sd_rect = self.detect_snapdeal_label_rect(page, width, height, lines=visual_lines)
            label_text = self._text_from_lines_in_rect(visual_lines, sd_rect)
            if not label_text or len(label_text) < 30:
                label_text = full_page_text
            sd_sku, sd_qty = self.extract_snapdeal_product_details(page, sd_rect)
            # If label sits on the left column (X < width * 0.75), Tax Invoice is on the right column
            if sd_rect.x1 < width * 0.75:
                inv_rect = fitz.Rect(sd_rect.x1, 0, width, height)
            elif sd_rect.y0 > 100.0:
                inv_rect = fitz.Rect(0, 0, width, sd_rect.y0)
            else:
                inv_rect = None

            inv_text = self._text_from_lines_in_rect(visual_lines, inv_rect) if inv_rect else ""
            return PageInspectionResult(
                page_number=page_index + 1,
                width=width,
                height=height,
                rotation=rotation,
                layout_type="split_label_invoice" if inv_rect else "full_label",
                label_rect=sd_rect,
                invoice_rect=inv_rect,
                is_safe_to_crop=True,
                is_flagged_for_review=False,
                full_text=label_text,
                top_half_text=label_text,
                bottom_half_text=inv_text,
                text_blocks=[],
                marketplace="Snapdeal",
                extracted_sku=sd_sku,
                extracted_qty=sd_qty,
            )

        # Step 0c: Check Amazon / Myntra labels (Upcoming platforms - tagged for mismatch validation)
        if self.is_amazon_label(top_header_text, full_page_text):
            return PageInspectionResult(
                page_number=page_index + 1,
                width=width,
                height=height,
                rotation=rotation,
                layout_type="full_label",
                label_rect=fitz.Rect(0, 0, width, height),
                invoice_rect=None,
                is_safe_to_crop=True,
                is_flagged_for_review=False,
                full_text=full_page_text,
                top_half_text=top_header_text,
                bottom_half_text="",
                text_blocks=[],
                marketplace="Amazon",
            )

        if self.is_myntra_label(top_header_text, full_page_text):
            return PageInspectionResult(
                page_number=page_index + 1,
                width=width,
                height=height,
                rotation=rotation,
                layout_type="full_label",
                label_rect=fitz.Rect(0, 0, width, height),
                invoice_rect=None,
                is_safe_to_crop=True,
                is_flagged_for_review=False,
                full_text=full_page_text,
                top_half_text=top_header_text,
                bottom_half_text="",
                text_blocks=[],
                marketplace="Myntra",
            )

        has_top_customer_box = bool(
            re.search(r"\b(customer\s*address|deliver\s*to\s*:)\b", top_header_text, re.I)
        )

        # -------------------------------------------------------------------------
        # Standard Meesho A4 (99% of e-commerce seller batches)
        # -------------------------------------------------------------------------
        if is_meesho_a4:
            # Step 1: Detect Standalone Tax Invoice pages FIRST.
            is_top_invoice = bool(RE_TAX_INVOICE_HEADER.search(top_header_text))

            if is_top_invoice and not has_top_customer_box:
                return PageInspectionResult(
                    page_number=page_index + 1,
                    width=width,
                    height=height,
                    rotation=rotation,
                    layout_type="tax_invoice",
                    label_rect=None,
                    invoice_rect=fitz.Rect(0, 0, width, height),
                    is_safe_to_crop=False,
                    is_flagged_for_review=False,
                    full_text=full_page_text,
                    top_half_text="",
                    bottom_half_text=full_page_text,
                    text_blocks=[],
                    marketplace="Meesho",
                )

            # Step 2: Dynamically detect complete 4-sided bounding rectangle (single get_drawings + zero extra text calls)
            crop_box = self.detect_meesho_label_rect(page, width, height, lines=visual_lines)
            crop_y1 = crop_box.y1

            # Step 3: Build reading-order shipping label text & geometric SKU directly from already-extracted words
            top_text = "\n".join(
                " ".join(w[4] for w in lw)
                for mid_y, lw in visual_lines
                if mid_y <= crop_y1 + 10.0
            ).strip()
            geom_sku, geom_qty = self._extract_meesho_product_sku_from_words(visual_lines, crop_y1 + 10.0)

            return PageInspectionResult(
                page_number=page_index + 1,
                width=width,
                height=height,
                rotation=rotation,
                layout_type="split_label_invoice",
                label_rect=crop_box,
                invoice_rect=fitz.Rect(0, crop_y1, width, height),
                is_safe_to_crop=True,
                is_flagged_for_review=False,
                full_text=top_text,
                top_half_text=top_text,
                bottom_half_text="",
                text_blocks=[],
                marketplace="Meesho",
                extracted_sku=geom_sku,
                extracted_qty=geom_qty,
            )


        # -------------------------------------------------------------------------
        # ULTRA-FAST PATH 2: Native 4x6 Thermal Roll Page
        # -------------------------------------------------------------------------
        if is_thermal_size:
            thermal_text = full_page_text
            mp = "Flipkart" if self.is_flipkart_label("", thermal_text) else ("Snapdeal" if self.is_snapdeal_label("", thermal_text) else "Meesho")
            geom_sku, geom_qty = (None, 1)
            if mp == "Meesho":
                geom_sku, geom_qty = self._extract_meesho_product_sku_from_words(visual_lines, height + 5.0)
            elif mp == "Snapdeal":
                geom_sku, geom_qty = self.extract_snapdeal_product_details(page, rect)
            return PageInspectionResult(
                page_number=page_index + 1,
                width=width,
                height=height,
                rotation=rotation,
                layout_type="full_label",
                label_rect=fitz.Rect(0, 0, width, height),
                invoice_rect=None,
                is_safe_to_crop=True,
                is_flagged_for_review=False,
                full_text=thermal_text,
                top_half_text=thermal_text,
                bottom_half_text="",
                text_blocks=[],
                marketplace=mp,
                extracted_sku=geom_sku,
                extracted_qty=geom_qty,
            )

        # -------------------------------------------------------------------------
        # ADAPTIVE FALLBACK: Non-standard / custom dimension PDF documents
        # -------------------------------------------------------------------------
        all_blocks = [
            b for b in page.get_text("blocks")
            if b[4] and b[4].strip()
        ]

        if not all_blocks:
            return PageInspectionResult(
                page_number=page_index + 1,
                width=width,
                height=height,
                rotation=rotation,
                layout_type="ambiguous",
                label_rect=fitz.Rect(0, 0, width, height),
                invoice_rect=None,
                is_safe_to_crop=False,
                is_flagged_for_review=True,
                review_reason="Empty page content.",
                marketplace="Meesho",
            )

        full_text = "\n".join(b[4].strip() for b in all_blocks if b[4] and b[4].strip())
        if self.is_flipkart_label("", full_text):
            fk_rect = self.detect_flipkart_label_rect(page, width, height)
            label_text = page.get_text("text", clip=fk_rect).strip()
            if not label_text or len(label_text) < 30:
                label_text = page.get_text("text", clip=fitz.Rect(0, 0, width, height * 0.52)).strip()
            inv_rect = fitz.Rect(0, fk_rect.y1, width, height)
            inv_text = page.get_text("text", clip=inv_rect).strip()
            return PageInspectionResult(
                page_number=page_index + 1,
                width=width,
                height=height,
                rotation=rotation,
                layout_type="split_label_invoice",
                label_rect=fk_rect,
                invoice_rect=inv_rect,
                is_safe_to_crop=True,
                is_flagged_for_review=False,
                full_text=label_text,
                top_half_text=label_text,
                bottom_half_text=inv_text,
                text_blocks=all_blocks,
                marketplace="Flipkart",
            )

        label_cutoff_y = height * 0.55
        upper_blocks = [b for b in all_blocks if b[1] < label_cutoff_y]
        lower_blocks = [b for b in all_blocks if b[3] > height * 0.45]

        has_shipping_in_label = any(
            RE_GENUINE_SHIPPING_LABEL.search(b[4]) or RE_SHIPPING_INDICATORS.search(b[4])
            for b in upper_blocks
        )
        if not has_shipping_in_label and not lower_blocks:
            has_shipping_in_label = any(
                RE_GENUINE_SHIPPING_LABEL.search(b[4]) or RE_SHIPPING_INDICATORS.search(b[4])
                for b in all_blocks
            )

        lower_text = " ".join(b[4] for b in lower_blocks)
        has_invoice_table = bool(
            RE_INVOICE_TABLE_START.search(lower_text)
            or ("tax invoice" in lower_text.lower() and "original" in lower_text.lower())
        )

        if not has_shipping_in_label and has_invoice_table:
            return PageInspectionResult(
                page_number=page_index + 1,
                width=width,
                height=height,
                rotation=rotation,
                layout_type="tax_invoice",
                label_rect=None,
                invoice_rect=fitz.Rect(0, 0, width, height),
                is_safe_to_crop=False,
                is_flagged_for_review=False,
                full_text=full_text,
                top_half_text="",
                bottom_half_text=full_text,
                text_blocks=all_blocks,
            )

        t_blocks = upper_blocks or all_blocks
        t_x0 = min(b[0] for b in t_blocks)
        t_x1 = max(b[2] for b in t_blocks)
        t_y0 = min(b[1] for b in t_blocks)

        crop_x0 = max(0.0, t_x0 - 4.0)
        crop_x1 = min(width, t_x1 + 4.0)
        crop_y0 = max(0.0, t_y0 - 4.0)

        if has_invoice_table:
            # Dynamically detect TAX INVOICE separator if available
            dyn_y = self.detect_tax_invoice_separator(page, width, height)
            if dyn_y and dyn_y > crop_y0 + 50.0:
                crop_y1 = dyn_y
            else:
                inv_y0 = min(
                    (b[1] for b in lower_blocks if RE_INVOICE_TABLE_START.search(b[4]) or RE_TAX_INVOICE_HEADER.search(b[4])),
                    default=height * 0.55,
                )
                crop_y1 = min(height, inv_y0 - 2.0)
        else:
            crop_y1 = min(height, max(b[3] for b in t_blocks) + 16.0)

        crop_box = fitz.Rect(crop_x0, crop_y0, crop_x1, crop_y1)
        layout_type = "split_label_invoice" if has_invoice_table else "full_label"

        return PageInspectionResult(
            page_number=page_index + 1,
            width=width,
            height=height,
            rotation=rotation,
            layout_type=layout_type,
            label_rect=crop_box,
            invoice_rect=fitz.Rect(0, crop_box.y1, width, height) if has_invoice_table else None,
            is_safe_to_crop=True,
            is_flagged_for_review=False,
            full_text=full_text,
            top_half_text=" ".join(b[4] for b in upper_blocks).strip() if upper_blocks else full_text,
            bottom_half_text=lower_text,
            text_blocks=all_blocks,
            marketplace="Snapdeal" if self.is_snapdeal_label("", full_text) else ("Flipkart" if self.is_flipkart_label("", full_text) else "Meesho"),
        )


pdf_inspector = PDFPageInspector()
