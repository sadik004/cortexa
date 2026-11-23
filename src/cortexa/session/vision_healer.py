"""CVPR 2019 Generalized IoU (GIoU) & Cosine Similarity Vision-Language Action Healer."""
from __future__ import annotations

import math
from typing import Any, Dict, Sequence, Tuple


class VisionLanguageActionHealer:
    """Verifies and heals shifted UI target bounding boxes using true CVPR 2019 GIoU and Cosine Similarity."""

    def compute_cosine_similarity(self, v1: Sequence[float], v2: Sequence[float]) -> float:
        if len(v1) != len(v2) or not v1:
            return 0.0
        dot = sum(float(a) * float(b) for a, b in zip(v1, v2))
        n1 = math.sqrt(sum(float(a) * float(a) for a in v1))
        n2 = math.sqrt(sum(float(b) * float(b) for b in v2))
        if n1 <= 1e-12 or n2 <= 1e-12:
            return 0.0
        return round(dot / (n1 * n2), 6)

    def compute_iou_and_giou(
        self,
        b1: Tuple[float, float, float, float],
        b2: Tuple[float, float, float, float],
    ) -> Tuple[float, float]:
        ix1, iy1 = max(float(b1[0]), float(b2[0])), max(float(b1[1]), float(b2[1]))
        ix2, iy2 = min(float(b1[2]), float(b2[2])), min(float(b1[3]), float(b2[3]))
        inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)

        a1 = max(0.0, float(b1[2]) - float(b1[0])) * max(0.0, float(b1[3]) - float(b1[1]))
        a2 = max(0.0, float(b2[2]) - float(b2[0])) * max(0.0, float(b2[3]) - float(b2[1]))
        union = a1 + a2 - inter
        iou = inter / union if union > 1e-12 else 0.0

        cx1, cy1 = min(float(b1[0]), float(b2[0])), min(float(b1[1]), float(b2[1]))
        cx2, cy2 = max(float(b1[2]), float(b2[2])), max(float(b1[3]), float(b2[3]))
        area_c = max(0.0, cx2 - cx1) * max(0.0, cy2 - cy1)
        if area_c <= 1e-12:
            return (round(iou, 4), round(iou, 4))
        giou = iou - ((area_c - union) / area_c)
        return (round(iou, 4), round(giou, 4))

    def evaluate_and_heal_click(
        self,
        vec_intended: Sequence[float],
        vec_scanned: Sequence[float],
        box_intended: Tuple[float, float, float, float],
        box_scanned: Tuple[float, float, float, float],
        threshold: float = 0.65,
    ) -> Dict[str, Any]:
        cos_sim = self.compute_cosine_similarity(vec_intended, vec_scanned)
        iou, giou = self.compute_iou_and_giou(box_intended, box_scanned)
        giou_norm = max(0.0, (giou + 1.0) / 2.0)
        composite = round(0.60 * cos_sim + 0.40 * giou_norm, 4)
        cx = round((float(box_scanned[0]) + float(box_scanned[2])) / 2.0, 2)
        cy = round((float(box_scanned[1]) + float(box_scanned[3])) / 2.0, 2)
        passed = (composite >= float(threshold)) and (iou > 0.0 or giou > -0.20)
        return {
            "decision": "PASS" if passed else "BLOCK",
            "status": "HEALED" if passed else "REJECTED",
            "cosine_similarity": round(cos_sim, 4),
            "iou": iou,
            "giou": giou,
            "composite_score": composite,
            "resolved_coords": (cx, cy),
        }

