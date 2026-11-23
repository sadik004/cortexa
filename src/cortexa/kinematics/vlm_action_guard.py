from __future__ import annotations





from dataclasses import dataclass

import math

from typing import Sequence, Tuple





class VLMGuardDiscrepancyException(Exception):

    """Raised when visual screenshot OCR text diverges from DOM button text (bait-and-switch trap)."""





    def __init__(self, dom_text: str, visual_text: str, similarity: float) -> None:

        super().__init__(

            f"VLM Guard Discrepancy: DOM='{dom_text}' vs Visual='{visual_text}' (similarity={similarity:.3f})"

        )

        self.dom_text = dom_text

        self.visual_text = visual_text

        self.similarity = similarity





@dataclass

class VLMActionVerdict:

    decision: str

    status: str

    cosine_similarity: float

    giou_normalized: float

    text_similarity: float

    composite_score: float

    resolved_coords: Tuple[float, float]





class UltimateVisionLanguageActionGuard:

    """Multimodal VLM guard checking DOM-vs-Screenshot text discrepancy, Cosine similarity, GIoU, and centroid healing."""





    def __init__(self, min_text_similarity: float = 0.60, min_composite_score: float = 0.65) -> None:

        self.min_text_similarity = min_text_similarity

        self.min_composite_score = min_composite_score





    @staticmethod

    def compute_text_similarity(dom_text: str, visual_text: str) -> float:

        # [AI_SLOT_START: COMPUTE_NORMALIZED_TEXT_SIMILARITY]

        s1 = " ".join((dom_text or "").strip().lower().split())

        s2 = " ".join((visual_text or "").strip().lower().split())

        if s1 == s2:

            return 1.0

        if not s1 or not s2:

            return 0.0

        n1, n2 = len(s1), len(s2)

        prev = list(range(n2 + 1))

        for i, c1 in enumerate(s1, 1):

            curr = [i] + [0] * n2

            for j, c2 in enumerate(s2, 1):

                cost = 0 if c1 == c2 else 1

                curr[j] = min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost)

            prev = curr

        return max(0.0, 1.0 - (prev[n2] / float(max(n1, n2))))

        # [AI_SLOT_END: COMPUTE_NORMALIZED_TEXT_SIMILARITY]





    def verify_visual_text_consistency(self, dom_text: str, visual_ocr_text: str) -> float:

        # [AI_SLOT_START: VERIFY_DOM_VS_SCREENSHOT_TEXT_CONSISTENCY]

        sim = self.compute_text_similarity(dom_text, visual_ocr_text)

        if sim < self.min_text_similarity:

            raise VLMGuardDiscrepancyException(dom_text=dom_text, visual_text=visual_ocr_text, similarity=sim)

        return sim

        # [AI_SLOT_END: VERIFY_DOM_VS_SCREENSHOT_TEXT_CONSISTENCY]





    @staticmethod

    def compute_cosine_similarity(v1: Sequence[float], v2: Sequence[float]) -> float:

        if len(v1) != len(v2) or not v1:

            return 0.0

        dot = sum(a * b for a, b in zip(v1, v2))

        n1 = math.sqrt(sum(a * a for a in v1))

        n2 = math.sqrt(sum(b * b for b in v2))

        if n1 <= 1e-12 or n2 <= 1e-12:

            return 0.0

        return max(-1.0, min(1.0, dot / (n1 * n2)))





    @staticmethod

    def compute_giou_normalized(

        b1: Tuple[float, float, float, float],

        b2: Tuple[float, float, float, float],

    ) -> float:

        ix1, iy1 = max(b1[0], b2[0]), max(b1[1], b2[1])

        ix2, iy2 = min(b1[2], b2[2]), min(b1[3], b2[3])

        inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)

        a1 = max(0.0, b1[2] - b1[0]) * max(0.0, b1[3] - b1[1])

        a2 = max(0.0, b2[2] - b2[0]) * max(0.0, b2[3] - b2[1])

        union = a1 + a2 - inter

        if union <= 1e-9:

            return 0.0

        iou = inter / union

        cx1, cy1 = min(b1[0], b2[0]), min(b1[1], b2[1])

        cx2, cy2 = max(b1[2], b2[2]), max(b1[3], b2[3])

        c_area = max(1e-9, (cx2 - cx1) * (cy2 - cy1))

        giou = iou - ((c_area - union) / c_area)

        return max(0.0, min(1.0, (giou + 1.0) / 2.0))





    def evaluate_and_heal_click(

        self,

        vec_intended: Sequence[float],

        vec_scanned: Sequence[float],

        box_intended: Tuple[float, float, float, float],

        box_scanned: Tuple[float, float, float, float],

        dom_text: str = "Continue",

        visual_ocr_text: str = "Continue",

    ) -> VLMActionVerdict:

        # [AI_SLOT_START: MULTIMODAL_VLM_ACTION_HEAL]

        txt_sim = self.verify_visual_text_consistency(dom_text, visual_ocr_text)

        cos_sim = self.compute_cosine_similarity(vec_intended, vec_scanned)

        giou_norm = self.compute_giou_normalized(box_intended, box_scanned)

        composite = round((0.45 * cos_sim) + (0.35 * giou_norm) + (0.20 * txt_sim), 4)

        cx = round((box_scanned[0] + box_scanned[2]) / 2.0, 2)

        cy = round((box_scanned[1] + box_scanned[3]) / 2.0, 2)

        passed = composite >= self.min_composite_score

        return VLMActionVerdict(

            decision="PASS" if passed else "BLOCK",

            status="HEALED" if passed else "REJECTED",

            cosine_similarity=round(cos_sim, 4),

            giou_normalized=round(giou_norm, 4),

            text_similarity=round(txt_sim, 4),

            composite_score=composite,

            resolved_coords=(cx, cy),

        )

        # [AI_SLOT_END: MULTIMODAL_VLM_ACTION_HEAL]
