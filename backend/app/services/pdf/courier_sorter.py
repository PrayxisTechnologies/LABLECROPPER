"""Courier partner detection and deterministic batch sorting service."""

import functools
import re
from typing import Dict, List, Optional, Tuple

# Known logistics partners with regex patterns ordered by frequency on Meesho / Indian E-commerce
COURIER_PATTERNS = [
    ("Valmo", [
        r"\bVALMO\w*\b",
        r"\bVL\d{8,}\b",
        r"\bPLO\-[A-Z0-9]*\b",
        r"\bVALMO\s+LOGISTICS\b",
    ]),
    ("Shadowfax", [
        r"\bSHADOWFAX\w*\b",
        r"\bSF\d{10,}\b",
        r"\bSFX\b",
    ]),
    ("Xpressbees", [
        r"\bXPRESS\s*BEES\b",
        r"\bXPRESSBEES\b",
        r"\b13409\d{9,}\b",
        r"\bXB\b",
    ]),
    ("Delhivery", [
        r"\bDELHIVERY\s+(SURFACE|EXPRESS|AIR)\b",
        r"\bDELHIVERY\b",
    ]),
    ("Ekart", [
        r"\bEKART\s+LOGISTICS\b",
        r"\bEKART\b",
        r"\bE-KART\b",
    ]),
    ("Ecom Express", [
        r"\bECOM\s+EXPRESS\b",
        r"\bECOM\b",
    ]),
    ("Blue Dart", [
        r"\bBLUE\s*DART\b",
        r"\bBLUEDART\b",
    ]),
    ("DTDC", [
        r"\bDTDC(\s+EXPRESS)?\b",
    ]),
    ("Amazon Shipping", [
        r"\bAMAZON\s+SHIPPING\b",
    ]),
]

# Tier 1: Explicit Courier Brand Names (Highest Priority - prevents AWB/SKU/code false positives)
EXPLICIT_COURIER_CHECKS = [
    ("Ekart", re.compile(r"\b(E[\s\-]?KART(?:\s+LOGISTICS)?)\b", re.I)),
    ("Valmo", re.compile(r"\bVALMO(?:\s+LOGISTICS)?\b", re.I)),
    ("Shadowfax", re.compile(r"\bSHADOWFAX(?:\s+LOGISTICS)?\b", re.I)),
    ("Xpressbees", re.compile(r"\b(XPRESS\s*BEES|XPRESSBEES)\b", re.I)),
    ("Delhivery", re.compile(r"\bDELHIVERY(?:\s+(?:SURFACE|EXPRESS|AIR))?\b", re.I)),
    ("Ecom Express", re.compile(r"\bECOM\s+EXPRESS\b", re.I)),
    ("Blue Dart", re.compile(r"\b(BLUE\s*DART|BLUEDART)\b", re.I)),
    ("DTDC", re.compile(r"\bDTDC(?:\s+EXPRESS)?\b", re.I)),
    ("Amazon Shipping", re.compile(r"\bAMAZON\s+SHIPPING\b", re.I)),
]

# Tier 2: Strict AWB / Tracking Prefixes (Evaluated ONLY if no explicit brand name is matched)
AWB_COURIER_CHECKS = [
    ("Ekart", re.compile(r"\b(FMP[PC]\s*\d{8,16}|FMP[A-Z]\d{8,16})\b", re.I)),
    ("Valmo", re.compile(r"\b(VL\s*\d{9,18}|PLO\-[A-Z0-9]{6,16})\b", re.I)),
    ("Shadowfax", re.compile(r"\b(SF\s*\d{8,14}\s*[A-Za-z]{0,5}|SFX\s*\d{7,14}\s*[A-Za-z]{0,5})\b", re.I)),
    ("Xpressbees", re.compile(r"\b(13409\d{9,14}|14\d{11,15}|XB\s*\d{8,16})\b", re.I)),
    ("Amazon Shipping", re.compile(r"\b(TBA\d{10,16}|ATS\d{8,16})\b", re.I)),
]

# Backward-compatible export
FAST_COURIER_CHECKS = EXPLICIT_COURIER_CHECKS + AWB_COURIER_CHECKS

RE_FLIPKART_CONTEXT = re.compile(
    r"\b(ordered\s+through\s+(?:flipkart|shopsy)|e[\s\-]?kart(?:\s+logistics)?|fmp[pc]\s*\d{8,16})\b",
    re.I,
)


def get_marketplace_rank(mp_name: str) -> int:
    """Deterministic marketplace sorting rank:
    Pehle saare Meesho (0), fir Flipkart / Shopsy (1), fir Snapdeal (2), fir Amazon (3), Myntra (4), etc.
    """
    clean = (mp_name or "Meesho").strip().lower()
    if "meesho" in clean:
        return 0
    if "flipkart" in clean or "shopsy" in clean:
        return 1
    if "snapdeal" in clean:
        return 2
    if "amazon" in clean:
        return 3
    if "myntra" in clean:
        return 4
    return 5


@functools.lru_cache(maxsize=2048)
def natural_sort_key(s: str) -> Tuple:
    """Natural alphanumeric sort key for letter-wise and number-wise ordering (cached for speed)."""
    return tuple(int(text) if text.isdigit() else text.lower() for text in re.split(r'(\d+)', str(s or "")))


class CourierSorterService:
    """Detects courier partners and provides deterministic batch sorting."""

    def detect_courier(
        self,
        text: str,
        header_text: Optional[str] = None,
        marketplace: Optional[str] = None,
    ) -> Tuple[str, float]:
        """Detect logistics provider from page text with strict Tier-1/Tier-2 hierarchy.

        Tier 1 checks explicit courier brand names (e.g. 'E-Kart Logistics', 'Shadowfax', 'Valmo')
        before Tier 2 AWB/tracking regexes, preventing random FSNs, SKUs, or hub codes (e.g. SF...)
        on Flipkart or other marketplaces from hijacking the courier classification.
        """
        target = header_text or text
        if not target:
            return "Unassigned", 0.0

        combined_sample = f"{header_text or ''}\n{text or ''}"
        is_flipkart = (
            (marketplace or "").strip().lower() in ("flipkart", "shopsy")
            or bool(RE_FLIPKART_CONTEXT.search(combined_sample))
        )

        # Flipkart/Shopsy labels primarily ship via Ekart Logistics; match Ekart/FMP* first
        if is_flipkart:
            ekart_brand = EXPLICIT_COURIER_CHECKS[0][1]
            ekart_awb = AWB_COURIER_CHECKS[0][1]
            if ekart_brand.search(combined_sample) or ekart_awb.search(combined_sample):
                return "Ekart", 0.99

        # Tier 1: Explicit Courier Brand Name in header_text, then full text
        for name, regex in EXPLICIT_COURIER_CHECKS:
            if regex.search(target):
                return name, 0.95

        if header_text and text and header_text != text:
            for name, regex in EXPLICIT_COURIER_CHECKS:
                if regex.search(text):
                    return name, 0.90

        # Tier 2: Strict AWB / Tracking Number Patterns (only when no explicit courier name matched)
        for name, regex in AWB_COURIER_CHECKS:
            if regex.search(target):
                return name, 0.88

        if header_text and text and header_text != text:
            for name, regex in AWB_COURIER_CHECKS:
                if regex.search(text):
                    return name, 0.82

        if is_flipkart:
            return "Ekart", 0.85

        return "Unassigned", 0.0

    def sort_records(self, records: List[Dict]) -> List[Dict]:
        """Deterministically sort processed label items by courier, then by order ref or source page.

        Unassigned items are placed at the end.
        """
        def sort_key(item: Dict) -> Tuple[int, str, str, int]:
            courier = item.get("courier_partner", "Unassigned")
            is_unassigned = 1 if courier == "Unassigned" else 0
            order_ref = str(item.get("order_id") or "")
            page_no = int(item.get("pno", item.get("page_number", 0)))
            return (is_unassigned, courier.lower(), order_ref, page_no)

        return sorted(records, key=sort_key)

    def sort_by_courier(self, records: List[Dict]) -> List[Dict]:
        """Group labels by courier partner (largest volume first, e.g. Valmo, then Shadowfax, then Xpress Bees),
        then by Main SKU and Sub-SKU."""
        from app.services.picklist.generator import get_main_sku_group

        # Count frequencies so the top courier (e.g. Valmo: 162) comes first, matching the summary list
        courier_frequencies: Dict[str, int] = {}
        for r in records:
            c = r.get("courier_partner", "Unassigned")
            courier_frequencies[c] = courier_frequencies.get(c, 0) + 1

        def courier_sort_key(item: Dict) -> Tuple[int, int, str, str, str, int]:
            courier = item.get("courier_partner", "Unassigned")
            is_unassigned = 1 if courier == "Unassigned" else 0
            freq = -courier_frequencies.get(courier, 0)
            sku_items = item.get("sku_items") or []
            if sku_items:
                primary_sku = getattr(sku_items[0], "sku", str(sku_items[0]))
                parent_desc = getattr(sku_items[0], "description", None)
                main_sku = item.get("main_sku") or (parent_desc.upper() if parent_desc else get_main_sku_group(primary_sku).upper())
            else:
                primary_sku = "ZZZ_UNMATCHED"
                main_sku = "ZZZ_UNMATCHED"
            page_no = int(item.get("pno", item.get("page_number", 0)))
            return (is_unassigned, freq, courier.lower(), main_sku, primary_sku.upper(), page_no)

        return sorted(records, key=courier_sort_key)

    def sort_by_sku(self, records: List[Dict]) -> List[Dict]:
        """Group labels by Main SKU first (Available/Saved SKUs first, then UNKNOWN, then UNMATCHED),
        using natural alphanumeric ordering (letter-wise and number-wise)."""
        from app.services.picklist.generator import get_main_sku_group

        def sku_sort_key(item: Dict) -> Tuple[int, List, List, int]:
            sku_items = item.get("sku_items") or []
            if sku_items:
                primary_sku = getattr(sku_items[0], "sku", str(sku_items[0]))
                parent_desc = getattr(sku_items[0], "description", None)
                main_sku = item.get("main_sku") or (parent_desc.upper() if parent_desc else get_main_sku_group(primary_sku).upper())
                sku_rank = 1 if main_sku in ("UNKNOWN", "UNKNOWN SKUS", "OTHER") else 0
            else:
                primary_sku = "ZZZ_UNMATCHED"
                main_sku = "ZZZ_UNMATCHED"
                sku_rank = 2
            idx = int(item.get("original_index", 0))
            return (sku_rank, natural_sort_key(main_sku), natural_sort_key(primary_sku), idx)

        return sorted(records, key=sku_sort_key)

    def sort_by_sku_and_courier(self, records: List[Dict]) -> List[Dict]:
        """Group first by Main SKU (Saved/Available first, then UNKNOWN, then UNMATCHED),
        then by Delivery Partner (e.g. Valmo, Shadowfax),
        then by Sub-SKU, then by original page sequence.
        Uses natural alphanumeric ordering letter-wise and number-wise.
        """
        from app.services.picklist.generator import get_main_sku_group

        def sku_courier_sort_key(item: Dict) -> Tuple[int, List, int, str, int, str, List, int]:
            sku_items = item.get("sku_items") or []
            if sku_items:
                primary_sku = getattr(sku_items[0], "sku", str(sku_items[0]))
                parent_desc = getattr(sku_items[0], "description", None)
                main_sku = item.get("main_sku") or (parent_desc.upper() if parent_desc else get_main_sku_group(primary_sku).upper())
                sku_rank = 1 if main_sku in ("UNKNOWN", "UNKNOWN SKUS", "OTHER") else 0
            else:
                primary_sku = "ZZZ_UNMATCHED"
                main_sku = "ZZZ_UNMATCHED"
                sku_rank = 2

            courier = item.get("courier_partner", "Unassigned")
            is_unassigned_courier = 1 if courier == "Unassigned" else 0
            mp = str(item.get("marketplace") or "Meesho").strip().lower()
            mp_rank = get_marketplace_rank(mp)
            idx = int(item.get("original_index", 0))

            return (
                sku_rank,
                natural_sort_key(main_sku),
                is_unassigned_courier,
                courier.lower(),
                mp_rank,
                mp,
                natural_sort_key(primary_sku),
                idx,
            )

        return sorted(records, key=sku_courier_sort_key)

    def sort_by_marketplace(self, records: List[Dict]) -> List[Dict]:
        """Group first by Marketplace Platform (strictly: Meesho -> Flipkart -> Snapdeal -> etc.),
        then by Courier, then by SKU, then by original page sequence.
        """
        def mp_sort_key(item: Dict) -> Tuple[int, str, str, str, int]:
            mp = str(item.get("marketplace") or "Meesho").strip().lower()
            mp_rank = get_marketplace_rank(mp)
            courier = str(item.get("courier_partner") or "Unassigned").strip().lower()
            sku_items = item.get("sku_items") or []
            if sku_items:
                primary_sku = getattr(sku_items[0], "sku", str(sku_items[0])).upper()
            else:
                primary_sku = "ZZZ_UNMATCHED"
            idx = int(item.get("original_index", 0))
            return (mp_rank, mp, courier, primary_sku, idx)

        return sorted(records, key=mp_sort_key)

    def sort_by_marketplace_sku_courier(self, records: List[Dict]) -> List[Dict]:
        """Group first by Marketplace Platform (Meesho -> Flipkart -> Snapdeal),
        then by Main SKU (Saved first, then UNKNOWN, then UNMATCHED),
        then by Courier, then by Sub-SKU, then by original index.
        Uses natural alphanumeric ordering letter-wise and number-wise.
        """
        from app.services.picklist.generator import get_main_sku_group

        def mp_sku_courier_sort_key(item: Dict) -> Tuple[int, str, int, List, int, str, List, int]:
            mp = str(item.get("marketplace") or "Meesho").strip().lower()
            mp_rank = get_marketplace_rank(mp)
            sku_items = item.get("sku_items") or []
            if sku_items:
                primary_sku = getattr(sku_items[0], "sku", str(sku_items[0]))
                parent_desc = getattr(sku_items[0], "description", None)
                main_sku = item.get("main_sku") or (parent_desc.upper() if parent_desc else get_main_sku_group(primary_sku).upper())
                sku_rank = 1 if main_sku in ("UNKNOWN", "UNKNOWN SKUS", "OTHER") else 0
            else:
                primary_sku = "ZZZ_UNMATCHED"
                main_sku = "ZZZ_UNMATCHED"
                sku_rank = 2

            courier = item.get("courier_partner", "Unassigned")
            is_unassigned_courier = 1 if courier == "Unassigned" else 0
            idx = int(item.get("original_index", 0))

            return (
                mp_rank,
                mp,
                sku_rank,
                natural_sort_key(main_sku),
                is_unassigned_courier,
                courier.lower(),
                natural_sort_key(primary_sku),
                idx,
            )

        return sorted(records, key=mp_sku_courier_sort_key)

    def sort_by_marketplace_courier(self, records: List[Dict]) -> List[Dict]:
        """Group first by Marketplace Platform (Meesho -> Flipkart -> Snapdeal),
        then by Delivery Partner, then by Main SKU, then by original index.
        """
        from app.services.picklist.generator import get_main_sku_group

        def mp_courier_sort_key(item: Dict) -> Tuple[int, str, int, str, int, List, List, int]:
            mp = str(item.get("marketplace") or "Meesho").strip().lower()
            mp_rank = get_marketplace_rank(mp)
            courier = item.get("courier_partner", "Unassigned")
            is_unassigned_courier = 1 if courier == "Unassigned" else 0
            sku_items = item.get("sku_items") or []
            if sku_items:
                primary_sku = getattr(sku_items[0], "sku", str(sku_items[0]))
                parent_desc = getattr(sku_items[0], "description", None)
                main_sku = item.get("main_sku") or (parent_desc.upper() if parent_desc else get_main_sku_group(primary_sku).upper())
                sku_rank = 1 if main_sku in ("UNKNOWN", "UNKNOWN SKUS", "OTHER") else 0
            else:
                primary_sku = "ZZZ_UNMATCHED"
                main_sku = "ZZZ_UNMATCHED"
                sku_rank = 2
            idx = int(item.get("original_index", 0))

            return (
                mp_rank,
                mp,
                is_unassigned_courier,
                courier.lower(),
                sku_rank,
                natural_sort_key(main_sku),
                natural_sort_key(primary_sku),
                idx,
            )

        return sorted(records, key=mp_courier_sort_key)

    def sort_by_sku_marketplace_courier(self, records: List[Dict]) -> List[Dict]:
        """Group first by Main SKU, then by Marketplace Platform (Meesho -> Flipkart -> Snapdeal),
        then by Delivery Partner, then by original index.
        Uses natural alphanumeric ordering letter-wise and number-wise.
        """
        from app.services.picklist.generator import get_main_sku_group

        def sku_mp_courier_sort_key(item: Dict) -> Tuple[int, List, int, str, int, str, List, int]:
            sku_items = item.get("sku_items") or []
            if sku_items:
                primary_sku = getattr(sku_items[0], "sku", str(sku_items[0]))
                parent_desc = getattr(sku_items[0], "description", None)
                main_sku = item.get("main_sku") or (parent_desc.upper() if parent_desc else get_main_sku_group(primary_sku).upper())
                sku_rank = 1 if main_sku in ("UNKNOWN", "UNKNOWN SKUS", "OTHER") else 0
            else:
                primary_sku = "ZZZ_UNMATCHED"
                main_sku = "ZZZ_UNMATCHED"
                sku_rank = 2

            mp = str(item.get("marketplace") or "Meesho").strip().lower()
            mp_rank = get_marketplace_rank(mp)
            courier = item.get("courier_partner", "Unassigned")
            is_unassigned_courier = 1 if courier == "Unassigned" else 0
            idx = int(item.get("original_index", 0))

            return (
                sku_rank,
                natural_sort_key(main_sku),
                mp_rank,
                mp,
                is_unassigned_courier,
                courier.lower(),
                natural_sort_key(primary_sku),
                idx,
            )

        return sorted(records, key=sku_mp_courier_sort_key)

    def sort_by_courier_sku_marketplace(self, records: List[Dict]) -> List[Dict]:
        """Group first by Delivery Partner, then by Main SKU,
        then by Marketplace Platform (Meesho -> Flipkart -> Snapdeal), then by original index.
        """
        from app.services.picklist.generator import get_main_sku_group

        def courier_sku_mp_sort_key(item: Dict) -> Tuple[int, str, int, List, int, str, List, int]:
            courier = item.get("courier_partner", "Unassigned")
            is_unassigned_courier = 1 if courier == "Unassigned" else 0
            sku_items = item.get("sku_items") or []
            if sku_items:
                primary_sku = getattr(sku_items[0], "sku", str(sku_items[0]))
                parent_desc = getattr(sku_items[0], "description", None)
                main_sku = item.get("main_sku") or (parent_desc.upper() if parent_desc else get_main_sku_group(primary_sku).upper())
                sku_rank = 1 if main_sku in ("UNKNOWN", "UNKNOWN SKUS", "OTHER") else 0
            else:
                primary_sku = "ZZZ_UNMATCHED"
                main_sku = "ZZZ_UNMATCHED"
                sku_rank = 2

            mp = str(item.get("marketplace") or "Meesho").strip().lower()
            mp_rank = get_marketplace_rank(mp)
            idx = int(item.get("original_index", 0))

            return (
                is_unassigned_courier,
                courier.lower(),
                sku_rank,
                natural_sort_key(main_sku),
                mp_rank,
                mp,
                natural_sort_key(primary_sku),
                idx,
            )

        return sorted(records, key=courier_sku_mp_sort_key)

    def sort_by_courier_marketplace_sku(self, records: List[Dict]) -> List[Dict]:
        """Group first by Delivery Partner, then by Marketplace Platform (Meesho -> Flipkart -> Snapdeal),
        then by Main SKU, then by original index.
        """
        from app.services.picklist.generator import get_main_sku_group

        def courier_mp_sku_sort_key(item: Dict) -> Tuple[int, str, int, str, int, List, List, int]:
            courier = item.get("courier_partner", "Unassigned")
            is_unassigned_courier = 1 if courier == "Unassigned" else 0
            mp = str(item.get("marketplace") or "Meesho").strip().lower()
            mp_rank = get_marketplace_rank(mp)
            sku_items = item.get("sku_items") or []
            if sku_items:
                primary_sku = getattr(sku_items[0], "sku", str(sku_items[0]))
                parent_desc = getattr(sku_items[0], "description", None)
                main_sku = item.get("main_sku") or (parent_desc.upper() if parent_desc else get_main_sku_group(primary_sku).upper())
                sku_rank = 1 if main_sku in ("UNKNOWN", "UNKNOWN SKUS", "OTHER") else 0
            else:
                primary_sku = "ZZZ_UNMATCHED"
                main_sku = "ZZZ_UNMATCHED"
                sku_rank = 2

            idx = int(item.get("original_index", 0))

            return (
                is_unassigned_courier,
                courier.lower(),
                mp_rank,
                mp,
                sku_rank,
                natural_sort_key(main_sku),
                natural_sort_key(primary_sku),
                idx,
            )

        return sorted(records, key=courier_mp_sku_sort_key)

    def sort_by_sku_courier_marketplace(self, records: List[Dict]) -> List[Dict]:
        """Group first by Main SKU, then by Courier Partner,
        then by Marketplace Platform (Meesho -> Flipkart -> Snapdeal),
        then by Sub-SKU, then by original index.
        Uses natural alphanumeric ordering letter-wise and number-wise.
        """
        from app.services.picklist.generator import get_main_sku_group

        def sku_courier_mp_sort_key(item: Dict) -> Tuple[int, List, int, str, int, str, List, int]:
            sku_items = item.get("sku_items") or []
            if sku_items:
                primary_sku = getattr(sku_items[0], "sku", str(sku_items[0]))
                parent_desc = getattr(sku_items[0], "description", None)
                main_sku = item.get("main_sku") or (parent_desc.upper() if parent_desc else get_main_sku_group(primary_sku).upper())
                sku_rank = 1 if main_sku in ("UNKNOWN", "UNKNOWN SKUS", "OTHER") else 0
            else:
                primary_sku = "ZZZ_UNMATCHED"
                main_sku = "ZZZ_UNMATCHED"
                sku_rank = 2

            courier = item.get("courier_partner", "Unassigned")
            is_unassigned_courier = 1 if courier == "Unassigned" else 0
            mp = str(item.get("marketplace") or "Meesho").strip().lower()
            mp_rank = get_marketplace_rank(mp)
            idx = int(item.get("original_index", 0))

            return (
                sku_rank,
                natural_sort_key(main_sku),
                is_unassigned_courier,
                courier.lower(),
                mp_rank,
                mp,
                natural_sort_key(primary_sku),
                idx,
            )

        return sorted(records, key=sku_courier_mp_sort_key)


courier_sorter_service = CourierSorterService()
