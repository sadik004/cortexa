"""Set-of-Mark (SoM) Multimodal Visual Grounding Agent with Zero-Token AWM Replay Cache."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Dict, List, Sequence


@dataclass(frozen=True)
class GroundedVisualAction:
    mark_id: int
    selector: str
    center_x: float
    center_y: float
    confidence: float
    used_zero_token_cache: bool


class SetOfMarkVLMAgent:
    """Assigns Set-of-Mark (SoM) IDs to interactive bounding boxes and caches grounded actions for zero-token replay."""

    def __init__(self) -> None:
        self._awm_cache: Dict[str, str] = {}

    def ground_and_plan(
        self,
        domain: str,
        goal: str,
        candidates: Sequence[Dict[str, Any]],
    ) -> GroundedVisualAction:
        # [AI_SLOT_START: GROUND_SET_OF_MARK_AND_CACHE_AWM]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Check `self._awm_cache` for `(domain, goal.lower())`. If cached selector exists in `candidates`, return immediately with `used_zero_token_cache=True`.
        # 2. Otherwise assign 1-indexed Set-of-Mark IDs `[1..N]`, score each candidate against `goal` tokens (`text`, `aria_label`, `selector`), cache the winning selector, and return `GroundedVisualAction`.
        if not candidates:
            raise ValueError("candidates cannot be empty")
        cache_key = f"{domain.lower().strip()}::{goal.lower().strip()}"
        cached_sel = self._awm_cache.get(cache_key)

        if cached_sel:
            for idx, c in enumerate(candidates, 1):
                if c.get("selector") == cached_sel:
                    cx = float(c.get("x", 0.0)) + float(c.get("w", 0.0)) / 2.0
                    cy = float(c.get("y", 0.0)) + float(c.get("h", 0.0)) / 2.0
                    return GroundedVisualAction(idx, cached_sel, round(cx, 2), round(cy, 2), 1.0, True)

        goal_tokens = set(re.findall(r"\w+", goal.lower(), re.UNICODE))
        best_idx = 0
        best_cand: Dict[str, Any] = {}
        best_score = 0.0

        for idx, c in enumerate(candidates, 1):
            blob = f"{c.get('text', '')} {c.get('aria_label', '')} {c.get('selector', '')}".lower()
            cand_tokens = set(re.findall(r"\w+", blob, re.UNICODE))
            overlap = len(goal_tokens & cand_tokens)
            if overlap == 0:
                continue
            score = overlap / max(1, len(goal_tokens))
            if score > best_score:
                best_score = score
                best_idx = idx
                best_cand = c

        if best_idx == 0 or best_score <= 0.0:
            return GroundedVisualAction(0, "", 0.0, 0.0, 0.0, False)

        sel = str(best_cand.get("selector", f"mark_{best_idx}"))
        conf = round(best_score, 4)
        if conf >= 0.75:
            self._awm_cache[cache_key] = sel
        cx = float(best_cand.get("x", 0.0)) + float(best_cand.get("w", 0.0)) / 2.0
        cy = float(best_cand.get("y", 0.0)) + float(best_cand.get("h", 0.0)) / 2.0
        return GroundedVisualAction(best_idx, sel, round(cx, 2), round(cy, 2), conf, False)
        # [AI_SLOT_END: GROUND_SET_OF_MARK_AND_CACHE_AWM]

