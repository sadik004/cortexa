"""3-Tier Self-Healing DOM Selector Resolver (Exact -> Semantic ARIA -> Fuzzy Similarity)."""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Dict, Optional, Sequence


@dataclass(frozen=True)
class DOMCandidateElement:
    css_selector: str
    tag: str
    element_id: str = ""
    data_testid: str = ""
    aria_label: str = ""
    role: str = ""
    text: str = ""
    classes: str = ""


@dataclass(frozen=True)
class SelectorResolution:
    requested_selector: str
    healed_selector: str
    strategy: str  # "TIER_1_EXACT" | "TIER_2_SEMANTIC" | "TIER_3_FUZZY" | "UNRESOLVED"
    confidence: float
    matched_candidate: Optional[DOMCandidateElement] = None


class ThreeTierSelectorResolver:
    """Resolves DOM elements across Exact, Semantic ARIA, and Fuzzy attribute similarity tiers."""

    def __init__(self, fuzzy_threshold: float = 0.62) -> None:
        if not (0.1 <= float(fuzzy_threshold) <= 1.0):
            raise ValueError("fuzzy_threshold must be in [0.1, 1.0]")
        self.fuzzy_threshold = float(fuzzy_threshold)
        self.healed_history: Dict[str, str] = {}

    @staticmethod
    def similarity(a: str, b: str) -> float:
        s1, s2 = (a or "").strip().lower(), (b or "").strip().lower()
        if not s1 or not s2:
            return 0.0
        return round(SequenceMatcher(None, s1, s2).ratio(), 4)

    def resolve(
        self,
        requested_selector: str,
        candidates: Sequence[DOMCandidateElement],
        *,
        semantic_hint: str = "",
    ) -> SelectorResolution:
        req = requested_selector.strip()
        known_healed = self.healed_history.get(req)

        for cand in candidates:
            if cand.css_selector == req or (cand.element_id and f"#{cand.element_id}" == req):
                return SelectorResolution(req, cand.css_selector, "TIER_1_EXACT", 1.0, cand)
        if known_healed:
            for cand in candidates:
                if cand.css_selector == known_healed:
                    return SelectorResolution(req, cand.css_selector, "TIER_1_EXACT", 0.99, cand)

        clean_query = (semantic_hint or req.lstrip("#.")).replace("_", " ").replace("-", " ").strip().lower()
        for cand in candidates:
            for field_val in (cand.data_testid, cand.aria_label, cand.text):
                if field_val and field_val.strip().lower() == clean_query:
                    self.healed_history[req] = cand.css_selector
                    return SelectorResolution(req, cand.css_selector, "TIER_2_SEMANTIC", 0.92, cand)

        best_cand: Optional[DOMCandidateElement] = None
        best_score = 0.0
        for cand in candidates:
            scores = [
                self.similarity(clean_query, cand.element_id.replace("_", " ").replace("-", " ")),
                self.similarity(clean_query, cand.data_testid.replace("_", " ").replace("-", " ")),
                self.similarity(clean_query, cand.aria_label),
                self.similarity(clean_query, cand.text),
                self.similarity(req, cand.css_selector),
            ]
            top_sim = max(scores)
            if top_sim > best_score:
                best_score = top_sim
                best_cand = cand

        if best_cand is not None and best_score >= self.fuzzy_threshold:
            self.healed_history[req] = best_cand.css_selector
            return SelectorResolution(req, best_cand.css_selector, "TIER_3_FUZZY", round(best_score, 4), best_cand)

        return SelectorResolution(req, req, "UNRESOLVED", 0.0, None)

