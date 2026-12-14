"""SKU extraction and picklist CSV generation service."""

import csv
import functools
import io
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from app.schemas.processing import (
    ExtractedSKU,
    MainSkuSummary,
    PicklistItem,
    SubSkuSummary,
)

# Common product/color keywords used for classifying parent Main SKUs
COLOR_KEYWORDS = [
    "BROWN", "GREEN", "BLACK", "BLUE", "RED", "PINK", "WHITE",
    "YELLOW", "GREY", "GRAY", "ORANGE", "PURPLE", "GOLD", "SILVER",
    "MAROON", "NAVY", "BEIGE", "KHAKI", "PEACH", "TEAL", "MAGENTA"
]

COLOR_PATTERNS = {
    c: re.compile(r"(?<![A-Za-z0-9])" + c + r"(?![A-Za-z0-9])")
    for c in COLOR_KEYWORDS
}

@functools.lru_cache(maxsize=1024)
def _compile_boundary_pattern(phrase_str: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(phrase_str) + r"(?![A-Za-z0-9])")


def get_main_sku_group(
    sku: str,
    sku_engine: Optional[Any] = None,
    user_skus: Optional[List[Dict]] = None,
    full_text: str = "",
    smart_sku_detection: bool = False,
) -> str:
    """Extract parent/main SKU category.
    - User's saved catalog SKUs are ALWAYS given 100% top priority.
    - If smart_sku_detection is False (default): Unrecognized variants stay strictly in UNKNOWN. System never guesses or invents pseudo-SKUs.
    - If smart_sku_detection is True: Clusters by letter/number patterns and distinguishing section keywords (e.g. GREEN, BLUE).
    """
    if not sku:
        return "UNKNOWN"

    sku_clean = sku.strip()

    # 1. First Priority: Check if SKUIntelligenceEngine matches a saved SKU in user's personal database
    if sku_engine:
        try:
            matched = sku_engine.find_parent_sku(sku_clean, full_text=full_text)
            if matched and matched.upper() not in ("OTHER", "UNMATCHED"):
                return matched.strip().upper()
        except Exception:
            pass

    # 2. Second Priority: Match against user's saved SKUs (skip if sku_engine already ran its identical index!)
    if user_skus and sku_engine is None:
        sku_clean_upper = sku_clean.upper()
        sku_clean_compact = re.sub(r"[\s_\-\.\/]+", "", sku_clean_upper)
        sku_clean_subtokens = set(t.upper() for t in re.findall(r"[A-Za-z]+|\d+", sku_clean))

        all_user_phrases: List[Tuple[str, str]] = []
        for u in user_skus:
            if not u.get("is_active", True):
                continue
            code_upper = (u.get("sku_code") or "").strip().upper()
            if not code_upper or code_upper in ("UNKNOWN", "UNMATCHED"):
                continue

            all_user_phrases.append((code_upper, code_upper))
            for kw in u.get("keywords", []) + u.get("aliases", []):
                kw_str = str(kw).strip().upper()
                if kw_str and kw_str not in ("UNKNOWN", "UNMATCHED") and (kw_str, code_upper) not in all_user_phrases:
                    all_user_phrases.append((kw_str, code_upper))

        # PASS 1: 100% EXACT MATCH on candidate SKU (Absolute Top Priority!)
        # If candidate SKU exactly equals a keyword/code, it MUST win immediately over any partial match
        for phrase_str, code_upper in all_user_phrases:
            compact_phrase = re.sub(r"[\s_\-\.\/]+", "", phrase_str)
            if phrase_str == sku_clean_upper or compact_phrase == sku_clean_compact:
                return code_upper

        # PASS 2: LONGEST MATCH (Length Priority: Sort by character length descending, then token count descending)
        # More specific/longer phrases (e.g. 'ROSPACK 80ML 0181' len 17) evaluate strictly before shorter ones ('ROSPACK 80ML' len 12)
        all_user_phrases.sort(
            key=lambda x: (len(x[0]), len(x[0].split())),
            reverse=True,
        )

        product_text_clean = ""
        if full_text:
            # Quarantine customer delivery address, return address, and courier headers so address text never leaks into SKUs
            lines = full_text.splitlines()
            kept_lines = []
            skip = False
            for ln in lines:
                ln_lower = ln.lower().strip()
                if any(hdr in ln_lower for hdr in ["ship to", "deliver to", "delivery address", "customer address", "shipping address", "return to", "sold by"]):
                    skip = True
                    continue
                if any(hdr in ln_lower for hdr in ["product", "sku", "item", "description", "order no", "sub order"]):
                    skip = False
                if not skip:
                    kept_lines.append(ln)
            product_text_clean = " ".join(kept_lines).upper()

        for phrase_str, code_upper in all_user_phrases:
            pattern = _compile_boundary_pattern(phrase_str)
            compact_phrase = phrase_str.replace(" ", "")
            if pattern.search(sku_clean_upper):
                return code_upper
            if phrase_str in sku_clean_subtokens or compact_phrase in sku_clean_subtokens:
                return code_upper
            if len(compact_phrase) >= 4 and compact_phrase in sku_clean_compact:
                return code_upper

            # Never match standalone generic color words (e.g. GREEN, BROWN, BLUE) in full label text or address!
            is_generic_color = phrase_str in COLOR_KEYWORDS or len(phrase_str) <= 4
            if not is_generic_color and product_text_clean:
                if pattern.search(product_text_clean) or (len(compact_phrase) >= 5 and compact_phrase in product_text_clean.replace(" ", "")):
                    return code_upper

    # If Smart SKU Detection is NOT turned on:
    # STRICT USER CONTROL: System NEVER invents or alters SKUs on its own!
    # Unmatched labels must stay strictly in UNKNOWN.
    if not smart_sku_detection:
        return "UNKNOWN"

    # 3. Third Priority (ONLY when smart_sku_detection is TRUE):
    # Sort letter & number wise and identify distinct section keywords (e.g. GREEN, BLUE, BROWN, etc.)
    # Strictly inspect candidate SKU string, never whole page text
    sku_upper = sku_clean.upper()
    for sec_kw in COLOR_KEYWORDS:
        pattern = COLOR_PATTERNS.get(sec_kw) or _compile_boundary_pattern(sec_kw)
        if pattern.search(sku_upper) or (len(sec_kw) >= 4 and sec_kw in sku_upper):
            # Check for common prefix e.g. 'RSPK GREEN 001' -> 'RSPK GREEN'
            prefix_match = re.match(r"^([A-Za-z0-9]+)[\s_\-]+(" + sec_kw + r")\b", sku_upper)
            if prefix_match:
                return f"{prefix_match.group(1)} {sec_kw}".upper()
            return sec_kw

    return "UNKNOWN"


# Regex patterns for Meesho label line items precompiled for maximum speed
COMPILED_SKU_PATTERNS = [
    re.compile(r"\bSKU\s*(?:Code|Name|ID|No)?\s*[:\-#]\s*([A-Za-z0-9_\-\.\/]+)", re.I),
    re.compile(r"\bItem\s*(?:Code|ID|Name)?\s*[:\-#]\s*([A-Za-z0-9_\-\.\/]+)", re.I),
    re.compile(r"\bProduct\s*(?:Code|ID)?\s*[:\-#]\s*([A-Za-z0-9_\-\.\/]+)", re.I),
]

COMPILED_QTY_PATTERNS = [
    re.compile(r"\b(?:Net\s*Qty|Net\s*Quantity|Total\s*Qty|Total\s*Quantity|Qty|Quantity)\s*[:\-#]?\s*(\d{1,3})\b", re.I),
    re.compile(r"\bQ\s*[:\-]\s*(\d{1,3})\b", re.I),
]

COMPILED_ORDER_PATTERNS = [
    re.compile(r"\b(?:Sub\s*Order\s*No|Suborder\s*ID|Suborder\s*No)\s*[:\-#]\s*([A-Za-z0-9_\-]+)", re.I),
    re.compile(r"\b(?:Order\s*No|Order\s*ID)\s*[:\-#]\s*([A-Za-z0-9_\-]+)", re.I),
    re.compile(r"\b(?:Snapdeal\s*Reference\s*No|Reference\s*No)\s*[:\-#]?\s*([A-Za-z0-9_\-]+)", re.I),
    re.compile(r"\b(SLP\d{8,14})\b", re.I),
]

RE_SKU_WORD = re.compile(r"\bSKU\b", re.I)
RE_SKU_COLON = re.compile(
    r"\bSKU\s*(?:Code|Name|ID|No)?\s*[:\-#]\s*([A-Za-z0-9_\-\.\/\s]+?)(?=\s*(?:Size|Qty|Quantity|Color|Order|Sub\s*Order|Pack|\n|$))",
    re.I,
)
RE_TABLE_MATCH = re.compile(
    r"\bSKU\b(?:\s+Size)?(?:\s+Qty)?(?:\s+Color)?(?:\s+Order(?:\s*No\.?)?)?[\s\r\n]+([A-Za-z0-9_\-\.\/\s]+?)(?=\s*(?:Size|Qty|Free\s*Size|One\s*Size|\b[SML]\b|\bXL\b|\bXXL\b|\bXXXL\b|\bNA\b|\d{15}|$))",
    re.I,
)
RE_KNOWN_PATTERN = re.compile(
    r"\b((?:Po\d+Green|Po10Green|rspk\d+brown|rspk10brown)[A-Za-z0-9_\-]*)\b",
    re.I,
)
RE_MEESHO_SUBORDER = re.compile(r"\b(\d{14,22}_\d+)\b")
RE_FLIPKART_ORDER = re.compile(r"\b(OD\s*[\-_]?\s*\d{12,24})\b", re.I)
RE_AMAZON_ORDER = re.compile(r"\b(\d{3}-\d{7}-\d{7})\b")
RE_ORDER_NO_COLUMN = re.compile(
    r"\bOrder\s*No\.?[\s\r\n]+(?:[^\n\r]*[\r\n]+){0,6}?(\d{15,22}(?:_\d+)?)\b",
    re.I,
)
RE_ORDER_FALLBACK = re.compile(r"\b(\d{15,22}(?:_\d+)?)\b")

EXCLUDED_SKU_WORDS: Set[str] = {
    # Column headers & Table keywords
    "QUANTITY", "QTY", "PRODUCT", "PRODUCT NAME", "PRODUCTNAME", "DESCRIPTION",
    "SKU", "SKU ID", "ITEM", "ITEMS", "TOTAL", "TOTAL ITEMS", "SIZE", "FREE SIZE",
    "ONE SIZE", "COLOR", "COLOUR", "ORDER", "ORDER NO", "ORDER ID", "SUB ORDER",
    "SUBORDER", "SUBORDER ID", "SUB ORDER NO", "SUBORDER CODE", "SUBORDERCODE",
    "SUB ORDER CODE", "REFERENCE NO", "SNAPDEAL REFERENCE NO",
    
    # Financial & Tax terms
    "AMOUNT ALREADY PAID", "ALREADY PAID", "AMOUNT", "PAID", "TAX", "INVOICE",
    "TAX INVOICE", "ORIGINAL", "ORIGINAL FOR RECIPIENT", "GSTIN", "SELLER GSTIN",
    "SELLER ADDRESS", "DELIVERY ADDRESS", "CUSTOMER ADDRESS", "ADDRESS",
    "PRICE", "RATE", "TOTAL INCLUSIVE OF TAXES", "IGST", "CGST", "SGST",
    "CASH TO BE COLLECTED", "CASH TO COLLECT", "AMOUNT TO BE COLLECTED",
    "COLLECT CASH ON DELIVERY", "TOTAL ITEMS",
    
    # Couriers & Logistics
    "DELHIVERY", "SHADOWFAX", "XPRESSBEES", "EKART", "VALMO", "ECOM EXPRESS",
    "BLUE DART", "DTDC", "AMAZON", "FLIPKART", "MEESHO", "SNAPDEAL",
    "PREPAID", "COD", "COLLECT CASH", "CASH TO COLLECT", "SURFACE", "EXPRESS",
    "AIR", "STANDARD", "STD", "BLR/RDD", "AWB", "AWB NO", "WAYBILL",
    
    # Standard boilerplate & notices
    "NOT FOR RESALE", "PRINTED AT", "RESALE", "CUSTOMER ACKNOWLEDGEMENT",
    "DECLARATION", "AUTHORIZED SIGNATORY", "NEED HELP", "SNAPDEAL APP",
    "PRIZE SCHEME", "LUCKY DRAWS", "LOTTERY", "FREE", "SHIP", "BILL", "SOLD",
    "CODE", "NAME", "UNMATCHED", "UNKNOWN", "UNKNOWN SKUS", "OTHER", "NA", "N/A",
    "CITY/STATE", "PIN", "PINCODE", "DATE", "PKD", "WEIGHT", "DIMENSIONS",
}

RE_CURRENCY_OR_NUMERIC = re.compile(
    r"^(?:rs\.?|inr|₹)?\s*[\d,]+(?:\.\d+)?\s*(?:rs\.?|inr|/-)?$",
    re.I,
)


def is_numeric_or_amount(val: str) -> bool:
    """Return True if value is a plain integer, decimal amount (e.g. 229.0), or currency string."""
    s = (val or "").strip()
    if not s:
        return True
    if RE_CURRENCY_OR_NUMERIC.match(s):
        return True
    if re.fullmatch(r"[\d\.,\s]+", s):
        return True
    return False


def is_valid_sku_candidate(cand: str) -> bool:
    """Validate whether candidate string is a real product SKU and not dummy text, truncated title, price, or a header."""
    if not cand:
        return False
    raw_str = cand.strip()
    # If ends with '..' or '...' or unicode ellipsis '…', it's a truncated product title/text, NOT a genuine SKU
    if raw_str.endswith("..") or raw_str.endswith("...") or raw_str.endswith("\u2026") or re.search(r"\.{2,}$", raw_str):
        return False
    cleaned = raw_str.strip(":,-#/|.")
    if len(cleaned) < 2 or cleaned.isdigit():
        return False
    if is_numeric_or_amount(cleaned):
        return False
    upper = cleaned.upper()
    if upper in EXCLUDED_SKU_WORDS:
        return False
    return True


def extract_pipe_sku_candidate(line: str) -> Tuple[Optional[str], Optional[str]]:
    """Extract (sku_candidate, numeric_suborder_id) from pipe-delimited rows like '77163553039 | RSPKPO10GREEN01'.

    Rejects pure numeric segments, currency amounts, truncated titles, and boilerplate/courier/header words.
    """
    if not line or "|" not in line:
        return None, None

    segments = [seg.strip().strip(":,-#/|.") for seg in line.split("|")]
    suborder_num: Optional[str] = None
    right_candidates: List[str] = []

    for idx, seg in enumerate(segments):
        if not seg:
            continue
        if re.fullmatch(r"\d{6,22}(?:_\d+)?", seg):
            if suborder_num is None:
                suborder_num = seg
            continue
        # Only consider segments that appear after at least one '|' separator
        if idx > 0:
            # Strip trailing standalone quantity token when PyMuPDF merges SKU + QTY on one line
            cleaned_seg = re.sub(r"\s+(?!0\d)\d{1,2}\s*$", "", seg).strip()
            if (
                cleaned_seg
                and re.search(r"[A-Za-z]", cleaned_seg)
                and not re.search(
                    r"\b(city/state|pin\b|delivery\s*address|seller\s*address|snapdeal|cash\s*to\s*be|amount\s*already|pkd\s*:)\b",
                    cleaned_seg,
                    re.I,
                )
                and is_valid_sku_candidate(cleaned_seg)
            ):
                right_candidates.append(cleaned_seg)

    if right_candidates:
        return right_candidates[-1], suborder_num
    return None, suborder_num


def select_snapdeal_sku_from_lines(table_lines: List[str]) -> Optional[str]:
    """Select the genuine Seller SKU from Snapdeal PRODUCT NAME / SUBORDER CODE table lines.

    Supports both:
    - PRODUCT NAME cells (Line 1: product title often truncated with '..', Line 2+: Seller SKU)
    - SUBORDER CODE cells (e.g. '77163553039 | RSPKPO10GREEN01' -> extracts 'RSPKPO10GREEN01')
    """
    clean_lines: List[str] = []
    for raw in table_lines:
        ln = (raw or "").strip()
        if not ln:
            continue
        header_check = ln.strip(":,-#/|.").upper()
        if header_check in (
            "QUANTITY",
            "QTY",
            "PRODUCT NAME",
            "PRODUCT",
            "PRODUCTNAME",
            "SUBORDER CODE",
            "SUBORDERCODE",
            "SUB ORDER CODE",
        ):
            continue
        if is_numeric_or_amount(ln):
            continue
        if re.search(
            r"\b(amount\s*already\s*paid|cash\s*to\s*be\s*collected|cash\s*to\s*collect|collect\s*cash|amount\s*to\s*be\s*collected|seller\s*address|seller\s*gstin|snapdeal\s*reference|snapdeal\s*does\s*not|slp\d|help\?|need\s*help)\b",
            ln,
            re.I,
        ):
            continue

        # Handle '<suborder_id> | <SKU>' format smartly
        pipe_sku, _ = extract_pipe_sku_candidate(ln)
        if pipe_sku:
            return pipe_sku

        # Strip trailing '|' if '|' wrapped before next line, or leading suborder digits if '|' was omitted
        ln = re.sub(r"^\d{6,22}\s*\|\s*", "", ln).strip()
        ln = re.sub(r"^\d{6,22}\s+(?=[A-Za-z])", "", ln).strip()
        if not ln or ln == "|" or is_numeric_or_amount(ln):
            continue
        clean_lines.append(ln)

    if not clean_lines:
        return None

    def _is_sku_like(val: str) -> bool:
        has_delim_sku = bool(re.search(r"[A-Za-z]", val) and re.search(r"[A-Za-z0-9]+[\.\-_\/][A-Za-z0-9]+", val))
        has_compact_alnum = bool(
            " " not in val.strip()
            and 4 <= len(val.strip()) <= 40
            and re.search(r"[A-Za-z]", val)
            and re.search(r"\d", val)
        )
        return has_delim_sku or has_compact_alnum

    # Prioritize line 2 onwards (since line 1 is always Product Title in Snapdeal PRODUCT NAME cell)
    if len(clean_lines) >= 2:
        later_valid = [l for l in clean_lines[1:] if is_valid_sku_candidate(l)]
        if later_valid:
            sku_like = [l for l in later_valid if _is_sku_like(l)]
            return sku_like[-1] if sku_like else later_valid[-1]

    non_truncated = [l for l in clean_lines if is_valid_sku_candidate(l)]
    if non_truncated:
        sku_like = [l for l in non_truncated if _is_sku_like(l)]
        return sku_like[-1] if sku_like else non_truncated[-1]

    # Last-resort fallback if even line 2 had trailing dots
    target = clean_lines[-1].rstrip(".")
    if is_valid_sku_candidate(target):
        return target
    return None


class PicklistGeneratorService:
    """Extracts SKUs and produces consolidated warehouse picking lists."""

    def extract_skus(
        self,
        text: str,
        known_wbl_id: Optional[str] = None,
    ) -> Tuple[List[ExtractedSKU], Optional[str]]:
        """Extract SKU items and genuine order identifier from label text.

        Returns (list_of_skus, detected_order_id).
        """
        if not text:
            return [], None

        order_id: Optional[str] = None

        # 1. Highest Priority: Meesho standard sub-order ID with underscore suffix (e.g. 345571562743113728_1)
        suborder_match = RE_MEESHO_SUBORDER.search(text)
        if suborder_match:
            order_id = re.sub(r"\s+", "", suborder_match.group(1)).strip()

        # 1b. Flipkart Order ID (e.g. OD438987223169162400)
        if not order_id:
            fk_order = RE_FLIPKART_ORDER.search(text)
            if fk_order:
                order_id = re.sub(r"[\s\-_]+", "", fk_order.group(1)).strip().upper()

        # 1c. Amazon Order ID (e.g. 402-1234567-1234567)
        if not order_id:
            amz_order = RE_AMAZON_ORDER.search(text)
            if amz_order:
                order_id = amz_order.group(1).strip()

        # 2. Priority: Order No. column lookup in label table
        if not order_id:
            col_match = RE_ORDER_NO_COLUMN.search(text)
            if col_match:
                cand = col_match.group(1).strip()
                if not known_wbl_id or cand != known_wbl_id:
                    order_id = cand

        # 3. Explicit prefix patterns (Order No: 12345, Sub Order No: ...)
        if not order_id:
            for pattern in COMPILED_ORDER_PATTERNS:
                match = pattern.search(text)
                if match:
                    cand = match.group(1).strip()
                    # Reject pure words like "SELLER", "NA", "DATE" — genuine order IDs contain >= 4 digits
                    if sum(c.isdigit() for c in cand) >= 4 and (not known_wbl_id or cand != known_wbl_id):
                        order_id = cand
                        break

        quantity = 1
        for pattern in COMPILED_QTY_PATTERNS:
            match = pattern.search(text)
            if match:
                try:
                    quantity = max(1, int(match.group(1).strip()))
                except ValueError:
                    quantity = 1
                break

        extracted_items: List[ExtractedSKU] = []
        seen_skus: Set[str] = set()

        def add_candidate(cand: str, qty: int = quantity):
            if not is_valid_sku_candidate(cand):
                return
            cleaned = cand.strip().strip(":,-#/|.")
            if not is_valid_sku_candidate(cleaned):
                return
            if cleaned.upper() not in seen_skus:
                seen_skus.add(cleaned.upper())
                extracted_items.append(
                    ExtractedSKU(
                        sku=cleaned,
                        quantity=qty,
                        order_id=order_id,
                    )
                )

        # 1. Line-by-line inspection (most accurate when newlines exist)
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        is_snapdeal_text = bool(
            re.search(r"\b(?:PRODUCT\s*NAME|PRODUCTNAME|SUB\s*ORDER\s*CODE|SUBORDERCODE)\b", text, re.I)
            and re.search(
                r"\b(snapdeal|slp\d{8,16}|amount\s*already\s*paid|cash\s*to\s*be\s*collected)\b",
                text,
                re.I,
            )
        )

        for idx, line in enumerate(lines):
            # Case B3: Snapdeal table header (PRODUCT NAME / SUBORDER CODE ... QUANTITY)
            if re.search(r"\b(?:PRODUCT\s*NAME|PRODUCTNAME|SUB\s*ORDER\s*CODE|SUBORDERCODE)\b", line, re.I):
                row_offset = 1
                table_lines: List[str] = []
                detected_qty = quantity

                while idx + row_offset < len(lines) and row_offset <= 25:
                    item_line = lines[idx + row_offset].strip()
                    # Stop boundary when table ends
                    if re.search(
                        r"\b(amount\s*already\s*paid|cash\s*to\s*be\s*collected|cash\s*to\s*collect|collect\s*cash|amount\s*to\s*be\s*collected|seller\s*address|seller\s*gstin|snapdeal\s*reference|snapdeal\s*does\s*not|slp\d|help\?|need\s*help)\b",
                        item_line,
                        re.I,
                    ):
                        break

                    # Header words repeat (e.g. QUANTITY) -> skip
                    clean_header_check = item_line.strip(":,-#/|.").upper()
                    if clean_header_check in (
                        "QUANTITY",
                        "QTY",
                        "PRODUCT NAME",
                        "PRODUCT",
                        "PRODUCTNAME",
                        "SUBORDER CODE",
                        "SUBORDERCODE",
                        "SUB ORDER CODE",
                    ):
                        row_offset += 1
                        continue

                    # If line is pure integer or decimal/currency (e.g. "1" or "229.0"), never treat as SKU
                    if is_numeric_or_amount(item_line):
                        if item_line.isdigit():
                            try:
                                val = int(item_line)
                                if 1 <= val <= 99:
                                    detected_qty = val
                            except ValueError:
                                pass
                        row_offset += 1
                        continue

                    # If line ends with quantity, e.g. "rospack.pck10.brown05 1"
                    q_match = re.search(r"\s+(\d{1,2})\s*$", item_line)
                    if q_match and not re.search(r"\s+0\d+\s*$", item_line):
                        try:
                            detected_qty = max(1, int(q_match.group(1)))
                            item_line = item_line[:q_match.start()].strip()
                        except ValueError:
                            pass

                    if item_line:
                        table_lines.append(item_line)

                    row_offset += 1

                if not order_id:
                    for t_ln in table_lines:
                        _, sub_ord = extract_pipe_sku_candidate(t_ln)
                        if sub_ord and (not known_wbl_id or sub_ord != known_wbl_id):
                            order_id = sub_ord
                            break

                chosen_sku = select_snapdeal_sku_from_lines(table_lines)
                if chosen_sku and is_valid_sku_candidate(chosen_sku):
                    add_candidate(chosen_sku, detected_qty)
                    break

            elif not is_snapdeal_text and RE_SKU_WORD.search(line):
                # Case A: SKU is followed by a colon/code on same line (e.g. SKU: BLU_KURTI_XL)
                same_match = RE_SKU_COLON.search(line)
                if same_match:
                    add_candidate(same_match.group(1))
                # Case B1: Flipkart / Shopsy SKU table (SKU ID | Description | QTY)
                elif re.search(r"\bSKU\s*ID\b", line, re.I) or ("description" in line.lower() and "qty" in line.lower()):
                    row_offset = 1
                    last_fk_item: Optional[ExtractedSKU] = None
                    while idx + row_offset < len(lines):
                        item_line = lines[idx + row_offset].strip()
                        if re.search(r"\b(not\s*for\s*resale|printed\s*at|tax\s*invoice|sold\s*by|gstin)\b", item_line, re.I):
                            break
                        if item_line.startswith("FMP") or item_line.startswith("OD"):
                            break

                        item_qty = 1
                        explicit_qty_found = False
                        sku_cand = ""
                        has_serial = bool(re.match(r"^\d+[\.\s|]+", item_line))

                        if "|" in item_line:
                            parts = [p.strip() for p in item_line.split("|")]
                            # Format 1: Serial | SKU ID | Description | QTY (e.g. "1 | Green 0193 | Rospack Daily... | 10")
                            if parts[0].isdigit() and len(parts) >= 2:
                                cand = parts[1].strip()
                                if is_valid_sku_candidate(cand):
                                    sku_cand = cand
                                    if len(parts) >= 4 and parts[3].isdigit():
                                        item_qty = max(1, int(parts[3]))
                                        explicit_qty_found = True
                                    elif len(parts) >= 3 and parts[2].isdigit():
                                        item_qty = max(1, int(parts[2]))
                                        explicit_qty_found = True
                            elif has_serial:
                                # Format 2: Serial+SKU | Description | QTY (e.g. "1 Rospack.pck10.AB040 | ROSPACK... | 10")
                                cand = re.sub(r"^\d+[\.\s]+", "", parts[0]).strip()
                                if is_valid_sku_candidate(cand):
                                    sku_cand = cand
                                    if len(parts) >= 3 and parts[2].isdigit():
                                        item_qty = max(1, int(parts[2]))
                                        explicit_qty_found = True
                                    else:
                                        q_match = re.search(r"\b(\d{1,3})\s*$", item_line)
                                        if q_match:
                                            item_qty = max(1, int(q_match.group(1)))
                                            explicit_qty_found = True
                        elif has_serial:
                            m_serial = re.match(r"^\d+[\.\s]+([A-Za-z0-9_\-\.]+(?:\s+[A-Za-z0-9_\-\.]+)?)\s+(.+)", item_line)
                            if m_serial:
                                cand = m_serial.group(1).strip()
                                if is_valid_sku_candidate(cand):
                                    sku_cand = cand
                                    q_match = re.search(r"\b(\d{1,3})\s*$", item_line)
                                    if q_match:
                                        val = max(1, int(q_match.group(1)))
                                        if val <= 500:
                                            item_qty = val
                                            explicit_qty_found = True
                            else:
                                # Handle row where only "1 Green 0193" is on the first line and Description/QTY are on next lines
                                m_only_sku = re.match(r"^\d+[\.\s]+([A-Za-z0-9_\-\.]+(?:\s+[A-Za-z0-9_\-\.]+)?)$", item_line)
                                if m_only_sku:
                                    cand = m_only_sku.group(1).strip()
                                    if is_valid_sku_candidate(cand):
                                        sku_cand = cand
                        elif last_fk_item is None and row_offset <= 3:
                            # Handle Flipkart/Shopsy row printed without pipe separator or leading serial index
                            cleaned_row = re.sub(r"\s+\d{1,3}\s*$", "", item_line).strip()
                            row_tokens = cleaned_row.split()
                            if row_tokens:
                                first_cand = row_tokens[0].strip()
                                two_tok = f"{row_tokens[0]} {row_tokens[1]}".strip() if len(row_tokens) >= 2 else ""
                                if two_tok and re.search(r"\d", two_tok) and is_valid_sku_candidate(two_tok) and len(row_tokens) >= 3:
                                    sku_cand = two_tok
                                elif is_valid_sku_candidate(first_cand):
                                    sku_cand = first_cand
                                if sku_cand:
                                    q_match = re.search(r"\b(\d{1,3})\s*$", item_line)
                                    if q_match:
                                        val = max(1, int(q_match.group(1)))
                                        if 1 <= val <= 500:
                                            item_qty = val
                                            explicit_qty_found = True

                        if sku_cand and is_valid_sku_candidate(sku_cand):
                            if not explicit_qty_found and quantity > 1:
                                item_qty = quantity
                            add_candidate(sku_cand, item_qty)
                            if extracted_items:
                                last_fk_item = extracted_items[-1]
                        elif last_fk_item is not None and not has_serial:
                            # Handle standalone QTY column line (e.g. "10") or wrapped description ending with QTY ("... Perfume 10")
                            net_m = re.search(
                                r"\b(?:Net\s*Qty|Net\s*Quantity|Total\s*Qty|Total\s*Quantity|Qty|Quantity)\s*[:\-#]?\s*(\d{1,3})\b",
                                item_line,
                                re.I,
                            )
                            if net_m:
                                val = max(1, int(net_m.group(1)))
                                if val <= 500:
                                    last_fk_item.quantity = val
                            elif item_line.isdigit():
                                val = max(1, int(item_line))
                                if 1 <= val <= 500 and last_fk_item.quantity == 1:
                                    last_fk_item.quantity = val
                            else:
                                q_tail = re.search(r"(?<!\bof\s)(?<![\-\/])\b(\d{1,3})\s*$", item_line, re.I)
                                if q_tail and last_fk_item.quantity == 1 and not re.search(r"-\s*\d{1,3}\s*$", item_line):
                                    val = max(1, int(q_tail.group(1)))
                                    if 1 <= val <= 500:
                                        last_fk_item.quantity = val
                        row_offset += 1

                    # If single Flipkart SKU row still has qty=1 while label has Net Qty / Total Qty > 1, apply it
                    if len(extracted_items) == 1 and extracted_items[0].quantity == 1 and quantity > 1:
                        extracted_items[0].quantity = quantity
                # Case B2: Standard Meesho table header (SKU Size Qty Color Order No.)
                else:
                    # Scan ahead skipping split header-only lines ("Size", "Qty", "Color", "Order No.")
                    for scan_offset in range(1, 8):
                        if idx + scan_offset >= len(lines):
                            break
                        cand_line = lines[idx + scan_offset].strip()
                        cand_hdr = cand_line.strip(":,-#/|.").upper()
                        if cand_hdr in ("SIZE", "QTY", "QUANTITY", "COLOR", "COLOUR", "ORDER", "ORDER NO", "ORDER NO."):
                            continue
                        if re.search(r"\b(tax\s*invoice|original\s*for\s*recipient|bill\s*of\s*supply|sold\s*by)\b", cand_line, re.I):
                            break

                        # Extract order ID if present in this line
                        order_match = re.search(r"\b(\d{15,22}(?:_\d+)?)\b", cand_line)
                        if order_match and not order_id:
                            order_id = order_match.group(1)

                        # Extract full real SKU string before Size / Qty / Color / Order
                        sku_candidate = re.split(
                            r"\s+(?:Free\s*Size|One\s*Size|Size\b|\b[SML]\b|\bXL\b|\bXXL\b|\bXXXL\b|\bNA\b|\d+\s*(?:NA|\d{15}))",
                            cand_line,
                            flags=re.I,
                        )[0].strip()

                        after_sku = cand_line[len(sku_candidate):] if sku_candidate and cand_line.startswith(sku_candidate) else cand_line
                        after_sku_no_order = re.sub(r"\b\d{14,22}(?:_\d+)?\b", "", after_sku)
                        item_qty = quantity
                        qty_m = re.search(r"\b(?:Qty|Q)?\s*[:\-]?\s*(\d{1,3})\b", after_sku_no_order, re.I)
                        if qty_m:
                            try:
                                val = max(1, int(qty_m.group(1)))
                                if val <= 500:
                                    item_qty = val
                            except ValueError:
                                pass

                        if sku_candidate and is_valid_sku_candidate(sku_candidate):
                            add_candidate(sku_candidate, item_qty)
                            break
                        else:
                            parts = cand_line.split()
                            if parts and is_valid_sku_candidate(parts[0]):
                                add_candidate(parts[0], item_qty)
                                break

        # 2. Table regex pattern (works even if lines were space-joined)
        if not extracted_items:
            table_match = RE_TABLE_MATCH.search(text)
            if table_match:
                add_candidate(table_match.group(1))

        # 3. Known product SKU pattern fallback (Po10Green..., rspk10brown..., Green..., Brown...)
        if not extracted_items:
            known_pattern = RE_KNOWN_PATTERN.search(text)
            if known_pattern:
                add_candidate(known_pattern.group(1))

        # 4. Standard key-value patterns (e.g. SKU: ABC123, Item Code: XYZ)
        if not extracted_items:
            for pattern in COMPILED_SKU_PATTERNS:
                for match in pattern.finditer(text):
                    add_candidate(match.group(1))

        # 5. Smart pipe-delimited suborder SKU fallback (e.g. "77163553039 | RSPKPO10GREEN01")
        if not extracted_items:
            in_address_block = False
            for ln in lines:
                ln_low = ln.lower()
                if any(hdr in ln_low for hdr in ("delivery address", "customer address", "seller address", "ship to", "deliver to")):
                    in_address_block = True
                    continue
                if any(hdr in ln_low for hdr in ("suborder code", "product name", "sku", "description", "quantity")):
                    in_address_block = False
                if in_address_block:
                    continue
                pipe_sku, sub_ord = extract_pipe_sku_candidate(ln)
                if sub_ord and not order_id and (not known_wbl_id or sub_ord != known_wbl_id):
                    order_id = sub_ord
                if pipe_sku and sub_ord:
                    add_candidate(pipe_sku, quantity)
                    break

        # Fallback for order ID extraction: find all 15-22 digit candidates, prioritizing non-waybill numbers
        if not order_id:
            for cand in RE_ORDER_FALLBACK.findall(text):
                cleaned_cand = cand.strip()
                # Skip if this number matches the courier Waybill / tracking number
                if known_wbl_id and cleaned_cand == known_wbl_id:
                    continue
                # Skip known courier AWB prefixes
                if cleaned_cand.startswith("13409") and len(cleaned_cand) <= 15:
                    continue
                order_id = cleaned_cand
                break

        if not order_id:
            slp_m = re.search(r"\b(SLP\d{8,16})\b", text, re.I)
            if slp_m:
                order_id = slp_m.group(1).upper()

        return extracted_items, order_id

    def group_skus_for_inspection(
        self,
        raw_labels: List[Dict],
        sku_engine: Optional[Any] = None,
        user_skus: Optional[List[Dict]] = None,
        smart_sku_detection: bool = False,
    ) -> Tuple[List[MainSkuSummary], List[SubSkuSummary]]:
        """Group extracted SKUs into Main Parent SKUs (e.g. GREEN, BROWN) and individual Sub-SKUs, prioritizing user's saved SKUs."""
        sku_map: Dict[str, Dict] = {}
        main_groups: Dict[str, Dict] = {}
        sku_to_main: Dict[str, str] = {}

        for item in raw_labels:
            skus: List[ExtractedSKU] = item.get("sku_items") or []
            courier = item.get("courier") or "Unassigned"
            lbl_raw_text = item.get("raw_text") or ""
            out_page = item.get("output_page_index")
            try:
                out_page_int = int(out_page) if out_page is not None else None
            except (TypeError, ValueError):
                out_page_int = None

            if not skus:
                m_name = "UNMATCHED"
                ord_ref = (item.get("order_id") or "").strip()
                has_real_ord = bool(ord_ref and sum(c.isdigit() for c in ord_ref) >= 4)
                if has_real_ord:
                    sku_key = f"Order {ord_ref} (SKU not found)"
                elif out_page_int is not None:
                    sku_key = f"Label Page {out_page_int} (SKU not found)"
                else:
                    sku_key = "SKU Not Detected on Label"

                if sku_key not in sku_map:
                    sku_map[sku_key] = {
                        "quantity": 0,
                        "label_count": 0,
                        "couriers": set(),
                        "page_numbers": set(),
                    }
                sku_map[sku_key]["quantity"] += 1
                sku_map[sku_key]["label_count"] += 1
                sku_map[sku_key]["couriers"].add(courier)
                if out_page_int is not None:
                    sku_map[sku_key]["page_numbers"].add(out_page_int)

                if m_name not in main_groups:
                    main_groups[m_name] = {
                        "total_quantity": 0,
                        "label_count": 0,
                        "courier_counts": {},
                        "sub_skus": [],
                        "page_numbers": set(),
                    }
                main_groups[m_name]["label_count"] += 1
                main_groups[m_name]["total_quantity"] += 1
                main_groups[m_name]["courier_counts"][courier] = (
                    main_groups[m_name]["courier_counts"].get(courier, 0) + 1
                )
                if out_page_int is not None:
                    main_groups[m_name]["page_numbers"].add(out_page_int)
                continue

            # Identify primary main SKU category for this label (O(1) memory cached)
            sku_str = skus[0].sku
            if sku_str in sku_to_main:
                primary_main_sku = sku_to_main[sku_str]
            else:
                matched_desc = getattr(skus[0], "description", None)
                if matched_desc and str(matched_desc).strip() and str(matched_desc).strip().upper() not in ("UNMATCHED", "UNKNOWN", "UNKNOWN SKUS", "OTHER"):
                    primary_main_sku = str(matched_desc).strip().upper()
                else:
                    primary_main_sku = get_main_sku_group(
                        sku_str,
                        sku_engine=sku_engine,
                        user_skus=user_skus,
                        full_text=lbl_raw_text,
                        smart_sku_detection=smart_sku_detection,
                    )
                sku_to_main[sku_str] = primary_main_sku

            if primary_main_sku not in main_groups:
                main_groups[primary_main_sku] = {
                    "total_quantity": 0,
                    "label_count": 0,
                    "courier_counts": {},
                    "sub_skus": [],
                    "page_numbers": set(),
                }
            main_groups[primary_main_sku]["label_count"] += 1
            main_groups[primary_main_sku]["courier_counts"][courier] = (
                main_groups[primary_main_sku]["courier_counts"].get(courier, 0) + 1
            )
            if out_page_int is not None:
                main_groups[primary_main_sku]["page_numbers"].add(out_page_int)

            for sku_obj in skus:
                sku_key = sku_obj.sku
                if sku_key not in sku_map:
                    sku_map[sku_key] = {
                        "quantity": 0,
                        "label_count": 0,
                        "couriers": set(),
                        "page_numbers": set(),
                    }
                sku_map[sku_key]["quantity"] += sku_obj.quantity
                sku_map[sku_key]["label_count"] += 1
                sku_map[sku_key]["couriers"].add(courier)
                if out_page_int is not None:
                    sku_map[sku_key]["page_numbers"].add(out_page_int)
                main_groups[primary_main_sku]["total_quantity"] += sku_obj.quantity

        def natural_sort_key(s: str):
            return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", s)]

        # Build SubSkuSummary list sorted alphabetically and numerically (letter and number wise)
        all_sub_skus: List[SubSkuSummary] = []
        for sku_name, data in sorted(sku_map.items(), key=lambda x: natural_sort_key(x[0])):
            is_unmatched_key = (
                sku_name == "UNMATCHED"
                or sku_name.startswith("UNMATCHED - ")
                or "(SKU not found)" in sku_name
                or sku_name == "SKU Not Detected on Label"
            )
            # Strictly filter out any header words, column labels, or dummy texts
            if not is_unmatched_key and not is_valid_sku_candidate(sku_name):
                continue

            if is_unmatched_key:
                main_cat = "UNMATCHED"
            elif sku_name in sku_to_main:
                main_cat = sku_to_main[sku_name]
            else:
                main_cat = get_main_sku_group(
                    sku_name,
                    sku_engine=sku_engine,
                    user_skus=user_skus,
                    smart_sku_detection=smart_sku_detection,
                )

            sub_item = SubSkuSummary(
                sku=sku_name,
                main_sku=main_cat,
                quantity=data["quantity"],
                label_count=data["label_count"],
                courier_partners=sorted(list(data["couriers"])),
                page_numbers=sorted(list(data.get("page_numbers") or [])),
            )
            all_sub_skus.append(sub_item)
            if main_cat in main_groups:
                main_groups[main_cat]["sub_skus"].append(sub_item)

        # Main SKU summaries sorted: Available/Saved SKUs first (Rank 0), then UNKNOWN (Rank 1), then UNMATCHED (Rank 2)
        def main_sort_key(item_tuple):
            name = item_tuple[0]
            upper = name.upper()
            if upper == "UNMATCHED":
                return (2, upper)
            if upper in ("UNKNOWN", "UNKNOWN SKUS", "OTHER"):
                return (1, upper)
            return (0, upper)

        main_sku_summaries: List[MainSkuSummary] = []
        for m_name, m_data in sorted(main_groups.items(), key=main_sort_key):
            main_sku_summaries.append(
                MainSkuSummary(
                    main_sku=m_name,
                    total_quantity=max(m_data["total_quantity"], m_data["label_count"]),
                    label_count=m_data["label_count"],
                    courier_counts=m_data["courier_counts"],
                    sub_skus=m_data.get("sub_skus", []),
                    page_numbers=sorted(list(m_data.get("page_numbers") or [])),
                )
            )

        return main_sku_summaries, all_sub_skus

    def build_picklist(
        self,
        label_records: List[Dict],
    ) -> Tuple[List[PicklistItem], str]:
        """Aggregate SKU items across all processed labels and generate CSV.

        Returns (list_of_picklist_items, csv_content_string).
        """
        # sku -> {quantity, label_count, couriers, orders, status}
        sku_map: Dict[str, Dict] = {}
        unmatched_count = 0
        unmatched_couriers: Set[str] = set()
        unmatched_orders: List[str] = []

        for record in label_records:
            skus: List[ExtractedSKU] = record.get("sku_items") or []
            courier = record.get("courier_partner") or "Unassigned"
            order_id = record.get("order_id")

            if not skus:
                unmatched_count += 1
                unmatched_couriers.add(courier)
                if order_id and order_id not in unmatched_orders:
                    unmatched_orders.append(order_id)
                continue

            for item in skus:
                sku_key = item.sku
                if sku_key not in sku_map:
                    sku_map[sku_key] = {
                        "total_quantity": 0,
                        "label_count": 0,
                        "couriers": set(),
                        "orders": [],
                        "status": "MATCHED",
                    }
                sku_map[sku_key]["total_quantity"] += item.quantity
                sku_map[sku_key]["label_count"] += 1
                sku_map[sku_key]["couriers"].add(courier)
                if item.order_id and item.order_id not in sku_map[sku_key]["orders"]:
                    sku_map[sku_key]["orders"].append(item.order_id)

        picklist_items: List[PicklistItem] = []

        # Add matched SKUs sorted by SKU name
        for sku, data in sorted(sku_map.items(), key=lambda x: x[0]):
            picklist_items.append(
                PicklistItem(
                    sku=sku,
                    total_quantity=data["total_quantity"],
                    label_count=data["label_count"],
                    courier_partners=sorted(list(data["couriers"])),
                    status="MATCHED",
                    order_references=data["orders"],
                )
            )

        # Include unmatched labels if any so total parcel count matches exactly
        if unmatched_count > 0:
            picklist_items.append(
                PicklistItem(
                    sku="UNMATCHED",
                    total_quantity=unmatched_count,
                    label_count=unmatched_count,
                    courier_partners=sorted(list(unmatched_couriers)),
                    status="UNMATCHED",
                    order_references=unmatched_orders,
                )
            )

        # Generate CSV content
        output = io.StringIO()
        writer = csv.writer(output, quoting=csv.QUOTE_MINIMAL)
        writer.writerow([
            "SKU",
            "Quantity",
            "Label Count",
            "Courier Partners",
            "Status",
            "Order References",
        ])

        for item in picklist_items:
            writer.writerow([
                item.sku,
                item.total_quantity,
                item.label_count,
                "; ".join(item.courier_partners),
                item.status,
                "; ".join(item.order_references) if item.order_references else "N/A",
            ])

        csv_content = output.getvalue()
        output.close()

        return picklist_items, csv_content


picklist_generator_service = PicklistGeneratorService()
