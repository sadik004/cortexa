from __future__ import annotations





from dataclasses import dataclass





from typing import List, Literal, Optional

from pydantic import BaseModel, Field





class SelectorTarget(BaseModel):

    strict_css: str

    semantic_role: Optional[str] = None

    inner_text: Optional[str] = None

    target_action: str = "click"





@dataclass

class ResolutionResult:

    resolved_selector: str

    resolved_tier: Literal["STRICT", "MEMORY", "SEMANTIC", "FUZZY"]

    success: bool

    confidence: float





class CascadingSelfHealingResolver:

    """4-Tier cascading selector resolver: Tier 1 Strict -> Tier 2 Memory -> Tier 3 Semantic -> Tier 4 Levenshtein Fuzzy."""





    def __init__(self, memory_cache: dict[str, str] | None = None) -> None:

        self.memory_cache = memory_cache or {}





    def levenshtein_ratio(self, s1: str, s2: str) -> float:

        # [AI_SLOT_START: LEVENSHTEIN_RATIO_DP]

        if s1 == s2:

            return 1.0

        n1, n2 = len(s1), len(s2)

        if n1 == 0 or n2 == 0:

            return 0.0

        prev = list(range(n2 + 1))

        for i, c1 in enumerate(s1, 1):

            curr = [i] + [0] * n2

            for j, c2 in enumerate(s2, 1):

                cost = 0 if c1 == c2 else 1

                curr[j] = min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost)

            prev = curr

        dist = prev[n2]

        return max(0.0, 1.0 - (dist / float(max(n1, n2))))

        # [AI_SLOT_END: LEVENSHTEIN_RATIO_DP]





    @staticmethod
    def _disambiguate_selector(el: dict[str, str], live_dom_elements: List[dict[str, str]]) -> str:
        raw_css = (el.get("css") or "").strip()
        bare_tags = {"a", "button", "div", "span", "p", "li", "input", "select", "textarea", "form", "section"}
        is_bare = raw_css.lower() in bare_tags or not raw_css
        match_count = sum(1 for item in live_dom_elements if (item.get("css") or "").strip() == raw_css) if raw_css else 0
        if not is_bare and match_count == 1:
            return raw_css

        tag = (raw_css.split(".")[0].split("#")[0].split("[")[0] if raw_css else "") or el.get("role") or "a"
        tag_name = tag if tag else "a"

        aria_label = el.get("aria_label") or el.get("aria-label")
        if aria_label:
            return f'{tag_name}[aria-label="{aria_label.strip()}"]'

        text = (el.get("text") or "").strip()
        if text:
            clean_text = text.replace('"', '\\"').replace("\n", " ")[:40].strip()
            return f'{tag_name}:has-text("{clean_text}")'

        role = el.get("role")
        if role and role.lower() != tag_name.lower():
            return f'{tag_name}[role="{role.strip()}"]'

        return raw_css or tag_name

    def resolve(self, target: SelectorTarget, live_dom_elements: List[dict[str, str]]) -> ResolutionResult:

        # [AI_SLOT_START: FOUR_TIER_CASCADING_RESOLVE]

        if not live_dom_elements:

            return ResolutionResult(resolved_selector="", resolved_tier="STRICT", success=False, confidence=0.0)





        # Tier 1: Strict CSS match

        for el in live_dom_elements:

            if el.get("css") == target.strict_css:

                return ResolutionResult(

                    resolved_selector=target.strict_css,

                    resolved_tier="STRICT",

                    success=True,

                    confidence=1.0,

                )





        # Tier 2: Memory Playbook Cache match

        cached_css = self.memory_cache.get(target.target_action)

        if cached_css:

            for el in live_dom_elements:

                if el.get("css") == cached_css or (self._disambiguate_selector(el, live_dom_elements) == cached_css):

                    return ResolutionResult(

                        resolved_selector=cached_css,

                        resolved_tier="MEMORY",

                        success=True,

                        confidence=0.95,

                    )





        # Tier 3: Semantic Role + Exact Case-Insensitive Inner Text match

        target_text_norm = (target.inner_text or "").strip().lower()

        target_role_norm = (target.semantic_role or "").strip().lower()

        for el in live_dom_elements:

            el_text = (el.get("text") or "").strip().lower()

            el_role = (el.get("role") or "").strip().lower()

            role_ok = (not target_role_norm) or (el_role == target_role_norm)

            if target_text_norm and role_ok and el_text == target_text_norm:

                disambiguated = self._disambiguate_selector(el, live_dom_elements)

                return ResolutionResult(

                    resolved_selector=disambiguated,

                    resolved_tier="SEMANTIC",

                    success=True,

                    confidence=0.90,

                )





        # Tier 4: Fuzzy Levenshtein similarity >= 0.80

        best_ratio = 0.0

        best_el = None

        for el in live_dom_elements:

            el_text = (el.get("text") or "").strip()

            el_role = (el.get("role") or "").strip().lower()

            role_ok = (not target_role_norm) or (el_role == target_role_norm)

            if target.inner_text and el_text and role_ok:

                r = self.levenshtein_ratio(target.inner_text.strip().lower(), el_text.lower())

                if r > best_ratio:

                    best_ratio = r

                    best_el = el

        if best_ratio >= 0.80 and best_el is not None:

            disambiguated = self._disambiguate_selector(best_el, live_dom_elements)

            return ResolutionResult(

                resolved_selector=disambiguated,

                resolved_tier="FUZZY",

                success=True,

                confidence=best_ratio,

            )





        return ResolutionResult(resolved_selector="", resolved_tier="FUZZY", success=False, confidence=0.0)

        # [AI_SLOT_END: FOUR_TIER_CASCADING_RESOLVE]

import math





class UltimateVisionLanguageActionGuard:

    """Computes Cosine similarity + Generalized IoU (GIoU) normalized to [0, 1] and heals drifted bounding-box clicks."""





    def __init__(self, min_confidence: float = 0.65) -> None:

        self.min_confidence = min_confidence





    @staticmethod

    def cosine_similarity(v1: List[float], v2: List[float]) -> float:

        if not v1 or not v2 or len(v1) != len(v2):

            return 0.0

        dot = sum(a * b for a, b in zip(v1, v2))

        n1 = math.sqrt(sum(a * a for a in v1))

        n2 = math.sqrt(sum(b * b for b in v2))

        if n1 <= 1e-12 or n2 <= 1e-12:

            return 0.0

        return max(0.0, min(1.0, dot / (n1 * n2)))





    @staticmethod

    def generalized_iou_normalized(box_a: List[float], box_b: List[float]) -> float:

        if all(abs(float(a) - float(b)) <= 1e-9 for a, b in zip(box_a, box_b)):

            return 1.0

        x1 = max(box_a[0], box_b[0])

        y1 = max(box_a[1], box_b[1])

        x2 = min(box_a[2], box_b[2])

        y2 = min(box_a[3], box_b[3])

        inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)

        area_a = max(0.0, box_a[2] - box_a[0]) * max(0.0, box_a[3] - box_a[1])

        area_b = max(0.0, box_b[2] - box_b[0]) * max(0.0, box_b[3] - box_b[1])

        union = area_a + area_b - inter

        if union <= 1e-9:

            return 0.0

        iou = inter / union

        cx1, cy1 = min(box_a[0], box_b[0]), min(box_a[1], box_b[1])

        cx2, cy2 = max(box_a[2], box_b[2]), max(box_a[3], box_b[3])

        c_area = max(1e-9, (cx2 - cx1) * (cy2 - cy1))

        giou = iou - ((c_area - union) / c_area)

        return max(0.0, min(1.0, (giou + 1.0) / 2.0))





    def evaluate_and_heal_click(

        self,

        vec_intended: List[float],

        vec_scanned: List[float],

        box_intended: List[float],

        box_scanned: List[float],

    ) -> dict[str, float | str | tuple[float, float]]:

        cos_sim = self.cosine_similarity(vec_intended, vec_scanned)

        giou_norm = self.generalized_iou_normalized(box_intended, box_scanned)

        score = round((0.55 * cos_sim) + (0.45 * giou_norm), 4)

        cx = (box_scanned[0] + box_scanned[2]) / 2.0

        cy = (box_scanned[1] + box_scanned[3]) / 2.0

        status = "HEALED" if (cos_sim >= 0.50 and score >= self.min_confidence) else "REJECTED"

        return {"status": status, "confidence_score": score, "healed_coords": (cx, cy)}
