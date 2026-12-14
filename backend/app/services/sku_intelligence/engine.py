"""Smart SKU Intelligence Engine for deterministic, explainable product matching."""

import re
from typing import Any, Dict, List, Optional, Set, Tuple
from app.core.logging import logger


def normalize_text(text: str) -> str:
    """Normalize text by converting to lowercase, removing non-alphanumeric punctuation, and collapsing whitespace."""
    if not text:
        return ""
    # Replace non-alphanumeric characters with spaces (preserve alphanumeric)
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", " ", text)
    # Collapse multiple whitespaces
    return " ".join(cleaned.lower().split())


class SKUIntelligenceEngine:
    """Intelligent SKU matching engine with explainable hierarchy and ambiguity detection."""

    def __init__(
        self,
        user_skus: List[Dict[str, Any]],
        user_decisions: Optional[List[Dict[str, Any]]] = None,
        sensitivity: str = "medium",
    ) -> None:
        """Initialize engine with user's active SKUs and saved decisions.

        user_skus: list of dicts from `user_skus` collection:
          - sku_code: str
          - product_name: str
          - keywords: list[str]
          - aliases: list[str]
          - priority: int
        """
        self.user_skus = [s for s in user_skus if s.get("is_active", True)]
        # Sort by priority descending so higher priority SKUs break ties
        self.user_skus.sort(key=lambda x: x.get("priority", 0), reverse=True)

        self.user_decisions = user_decisions or []
        self.sensitivity = sensitivity

        # Build fast lookup indexes
        self._build_indexes()

    def _build_indexes(self) -> None:
        """Pre-index canonical codes, keywords, and decisions with strict length-first hierarchy."""
        # 1. Canonical codes map: UPPERCASE code -> sku_code
        self.canonical_map: Dict[str, str] = {}
        for s in self.user_skus:
            code = s.get("sku_code", "").strip()
            if code:
                self.canonical_map[code.upper()] = code

        # 2. Decisions map: normalized_product_text -> chosen_sku
        # Only allow decisions whose chosen_sku still exists in the user's active Personal SKU Database
        # so unsaved splits or deleted SKUs can NEVER resurrect as ghost groups on future crops.
        self.decisions_map: Dict[str, str] = {}
        active_codes_upper = set(self.canonical_map.keys())
        for d in self.user_decisions:
            norm = d.get("normalized_product_text", "").strip()
            chosen = d.get("chosen_sku", "").strip()
            if norm and chosen and chosen.upper() in active_codes_upper:
                self.decisions_map[norm] = self.canonical_map[chosen.upper()]

        # 3. Build unified indexed phrases list: (norm_phrase, sku_code, is_canonical, priority)
        # All saved phrases (SKU codes, keywords, aliases) are indexed and sorted so that longer,
        # more specific phrases (e.g. 'rospack 80ml') are evaluated strictly before shorter phrases ('rospack').
        self.all_phrases: List[Tuple[str, str, bool, int]] = []
        seen_phrase_sku: Set[Tuple[str, str]] = set()

        for s in self.user_skus:
            code = s.get("sku_code", "").strip()
            if not code:
                continue
            prio = int(s.get("priority", 0))

            # Canonical SKU code
            norm_code = normalize_text(code)
            if norm_code and (norm_code, code) not in seen_phrase_sku:
                self.all_phrases.append((norm_code, code, True, prio))
                seen_phrase_sku.add((norm_code, code))

            # Keywords
            for kw in s.get("keywords", []):
                norm_kw = normalize_text(kw)
                if norm_kw and (norm_kw, code) not in seen_phrase_sku:
                    self.all_phrases.append((norm_kw, code, False, prio))
                    seen_phrase_sku.add((norm_kw, code))

            # Aliases
            for alias in s.get("aliases", []):
                norm_al = normalize_text(alias)
                if norm_al and (norm_al, code) not in seen_phrase_sku:
                    self.all_phrases.append((norm_al, code, False, prio))
                    seen_phrase_sku.add((norm_al, code))

            # Product name
            norm_name = normalize_text(s.get("product_name", ""))
            if norm_name and len(norm_name) >= 3 and (norm_name, code) not in seen_phrase_sku:
                self.all_phrases.append((norm_name, code, False, prio))
                seen_phrase_sku.add((norm_name, code))

        # Sort all phrases: Longer character length first, then longer token counts, then canonical, then priority
        self.all_phrases.sort(
            key=lambda x: (len(x[0]), len(x[0].split()), 1 if x[2] else 0, x[3]),
            reverse=True,
        )

        # Keyword index mapping: phrase -> list of SKU codes
        self.keyword_index: Dict[str, List[str]] = {}
        for p, code, _, _ in self.all_phrases:
            if p not in self.keyword_index:
                self.keyword_index[p] = []
            if code not in self.keyword_index[p]:
                self.keyword_index[p].append(code)

        # Precompute O(1) exact maps and pre-compiled regexes for 50x faster throughput
        self._exact_phrase_map: Dict[str, Tuple[str, str]] = {}
        self._compact_exact_map: Dict[str, Tuple[str, str]] = {}
        self._compiled_phrases: List[Tuple[str, str, bool, int, re.Pattern, str, Tuple[str, ...]]] = []

        for phrase, code, is_canonical, prio in self.all_phrases:
            m_type = "candidate_canonical" if is_canonical else "candidate_keyword"
            compact_p = phrase.replace(" ", "")
            if phrase not in self._exact_phrase_map:
                self._exact_phrase_map[phrase] = (code, m_type)
            if compact_p and compact_p not in self._compact_exact_map:
                self._compact_exact_map[compact_p] = (code, m_type)
            compiled_re = re.compile(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])")
            tokens = tuple(phrase.split())
            self._compiled_phrases.append(
                (phrase, code, is_canonical, prio, compiled_re, compact_p, tokens)
            )

        self._compiled_decisions: List[Tuple[str, str, re.Pattern]] = [
            (saved_snippet, chosen, re.compile(r"(?<![a-z0-9])" + re.escape(saved_snippet) + r"(?![a-z0-9])"))
            for saved_snippet, chosen in self.decisions_map.items()
            if len(saved_snippet) >= 10
        ]

    _GENERIC_COLORS = frozenset({
        "brown", "green", "black", "blue", "red", "pink", "white",
        "yellow", "grey", "gray", "orange", "gold", "silver",
    })
    _RE_SUBTOKENS = re.compile(r"[A-Za-z]+|\d+")

    def match_label_text(
        self,
        raw_text: str,
        candidate_sku: Optional[str] = None,
    ) -> Tuple[Optional[str], str, float, bool, List[str]]:
        """Match label text and optional candidate SKU against user's saved database.

        Priority Hierarchy:
        1. Exact Match on Candidate SKU (100% Top Priority)
        2. Longest Partial Phrase Match in Candidate SKU (Length Priority: longer phrases evaluate strictly before shorter ones)
        3. Exact/Longest Phrase Match in Full Label Text
        4. Multi-token Word Match from user's saved SKUs
        5. Specific Saved User Decisions
        """
        # -------------------------------------------------------------
        # Level 0: Direct Targeted Candidate SKU Match
        # -------------------------------------------------------------
        if candidate_sku and candidate_sku.strip() and candidate_sku.strip().upper() != "UNMATCHED":
            cand_clean = candidate_sku.strip()
            norm_cand = normalize_text(cand_clean)
            compact_cand = norm_cand.replace(" ", "")

            # Phase 0A: 100% EXACT MATCH on Candidate SKU (O(1) hash lookup!)
            exact_hit = self._exact_phrase_map.get(norm_cand) or (
                self._compact_exact_map.get(compact_cand) if compact_cand else None
            )
            if exact_hit:
                code, m_type = exact_hit
                return code, m_type, 1.0, False, [code]

            # Direct exact match in user saved decisions
            if norm_cand in self.decisions_map:
                chosen = self.decisions_map[norm_cand]
                return chosen, "saved_decision_cand", 1.0, False, [chosen]

            cand_subtokens = set(t.lower() for t in self._RE_SUBTOKENS.findall(cand_clean))

            # Phase 0B: LONGEST PARTIAL MATCH on Candidate SKU (Length Priority)
            for phrase, code, is_canonical, _, compiled_re, compact_phrase, _ in self._compiled_phrases:
                # 1. Word-boundary match (guarded by O(n) C substring pre-check)
                if phrase in norm_cand and compiled_re.search(norm_cand):
                    m_type = "candidate_canonical" if is_canonical else "candidate_keyword"
                    return code, m_type, 0.98, False, [code]

                # 2. Sub-token boundary match (e.g. 'rspk10brown002' -> tokens ['rspk', '10', 'brown', '002'])
                if phrase in cand_subtokens or compact_phrase in cand_subtokens:
                    m_type = "candidate_token" if is_canonical else "candidate_keyword"
                    return code, m_type, 0.95, False, [code]

                # 3. Compact substring match for distinct keywords (e.g. 'brown' inside 'rspk10brown002')
                if len(compact_phrase) >= 4 and compact_phrase in compact_cand:
                    m_type = "candidate_submatch" if is_canonical else "candidate_keyword"
                    return code, m_type, 0.92, False, [code]

            # Multi-token candidate match (longer token sets first)
            cand_words = set(norm_cand.split())
            for _, code, _, _, _, _, tokens in self._compiled_phrases:
                if len(tokens) >= 2 and all(t in cand_words or t in cand_subtokens for t in tokens):
                    return code, "candidate_tokens", 0.90, False, [code]

        if not raw_text:
            return None, "no_text", 0.0, False, []

        # Quarantine customer delivery address, return address, and courier blocks
        # so address names/streets never trigger SKU classification
        clean_lines = []
        skip_block = False
        for ln in raw_text.splitlines():
            ln_low = ln.lower().strip()
            if any(hdr in ln_low for hdr in ("ship to", "deliver to", "delivery address", "customer address", "buyer", "return to", "sold by", "blue dart")):
                skip_block = True
                continue
            if any(hdr in ln_low for hdr in ("product", "sku", "item", "description", "order no", "sub order")):
                skip_block = False
            if not skip_block:
                clean_lines.append(ln)

        isolated_raw = "\n".join(clean_lines) if clean_lines else raw_text
        norm_label = normalize_text(isolated_raw)
        label_words = set(norm_label.split())
        label_subtokens = set(t.lower() for t in self._RE_SUBTOKENS.findall(isolated_raw))
        compact_label = norm_label.replace(" ", "")

        # -------------------------------------------------------------
        # Level 1: Longest Saved Phrase Match in Label Text
        # -------------------------------------------------------------
        for phrase, code, is_canonical, _, compiled_re, compact_phrase, _ in self._compiled_phrases:
            if phrase in self._GENERIC_COLORS or len(phrase) <= 4:
                continue

            if phrase in norm_label and compiled_re.search(norm_label):
                m_type = "exact_canonical" if is_canonical else "exact_keyword"
                return code, m_type, 0.98, False, [code]
            if phrase in label_subtokens or compact_phrase in label_subtokens:
                m_type = "token_canonical" if is_canonical else "token_keyword"
                return code, m_type, 0.95, False, [code]
            if len(compact_phrase) >= 4 and compact_phrase in compact_label:
                m_type = "submatch_canonical" if is_canonical else "submatch_keyword"
                return code, m_type, 0.92, False, [code]

        # -------------------------------------------------------------
        # Level 2: Multi-Token Match (All words in phrase appear in label)
        # -------------------------------------------------------------
        for _, code, _, _, _, _, tokens in self._compiled_phrases:
            if len(tokens) >= 2 and all(t in label_words or t in label_subtokens for t in tokens):
                return code, "multi_token_match", 0.85, False, [code]

        # -------------------------------------------------------------
        # Level 3: Saved User Decision Match (Strict boundaries only)
        # -------------------------------------------------------------
        if norm_label in self.decisions_map:
            chosen = self.decisions_map[norm_label]
            return chosen, "saved_decision", 0.90, False, [chosen]

        if candidate_sku:
            norm_cand_only = normalize_text(candidate_sku)
            if norm_cand_only in self.decisions_map:
                chosen = self.decisions_map[norm_cand_only]
                return chosen, "saved_decision_cand", 0.90, False, [chosen]

        for saved_snippet, chosen, s_compiled in self._compiled_decisions:
            if saved_snippet in norm_label and s_compiled.search(norm_label):
                return chosen, "saved_decision_partial", 0.80, False, [chosen]

        return None, "unmatched", 0.0, False, []

    def find_parent_sku(
        self,
        sku_or_candidate: str,
        full_text: str = "",
    ) -> Optional[str]:
        """Resolve a parent Main SKU from user's personal database for a given SKU string or label text."""
        matched, _, conf, _, _ = self.match_label_text(
            raw_text=full_text,
            candidate_sku=sku_or_candidate,
        )
        return matched
