"""Unified Biomechanical PageSession Orchestrating L2 Kinematics & L3 Self-Healing Selectors."""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence, Tuple

from cortexa.kinematics.cognitive_typos import CognitiveTypoEngine
from cortexa.kinematics.input_bridge import CDPAndOSInputBridge
from cortexa.kinematics.pre_click_stream import PreClickStreamGenerator, compute_teleport_click_ratio
from cortexa.kinematics.wheel_scroll import NewtonianScrollEngine, compute_scroll_speed_variance
from cortexa.session.selector_resolver import DOMCandidateElement, ThreeTierSelectorResolver


class BiomechanicalPageSession:
    """High-level browser page session uniting 3-tier selector healing with human biomechanics."""

    def __init__(self, seed: Optional[int] = 42) -> None:
        self.seed = seed
        self.cursor_pos: Tuple[float, float] = (120.0, 90.0)
        self.resolver = ThreeTierSelectorResolver(fuzzy_threshold=0.62)
        self.pre_click = PreClickStreamGenerator(seed=seed)
        self.typos = CognitiveTypoEngine(base_wpm=68.0, typo_probability=0.05, seed=seed)
        self.scroller = NewtonianScrollEngine(seed=seed)
        self.cdp_bridge = CDPAndOSInputBridge()

    def human_click(
        self,
        selector: str,
        candidates: Sequence[DOMCandidateElement],
        target_bbox: Tuple[float, float, float, float] = (300.0, 220.0, 120.0, 44.0),
        semantic_hint: str = "",
    ) -> Dict[str, Any]:
        resolution = self.resolver.resolve(selector, candidates, semantic_hint=semantic_hint)
        if resolution.strategy == "UNRESOLVED":
            raise LookupError(f"Could not resolve selector: {selector}")

        stream = self.pre_click.generate_pre_click_stream(
            start=self.cursor_pos,
            target_bbox=target_bbox,
            steps=20,
            seed=self.seed,
        )
        self.cursor_pos = (float(stream[-1]["x"]), float(stream[-1]["y"]))
        cdp_batch = self.cdp_bridge.compile_cdp_mouse_batch(stream)
        return {
            "action": "click",
            "requested_selector": selector,
            "healed_selector": resolution.healed_selector,
            "resolution_strategy": resolution.strategy,
            "landing_coords": self.cursor_pos,
            "teleport_click_ratio": compute_teleport_click_ratio(stream),
            "cdp_command_count": len(cdp_batch),
            "is_trusted_cdp": all(c["is_trusted_cdp"] for c in cdp_batch),
        }

    def human_fill(
        self,
        selector: str,
        text: str,
        candidates: Sequence[DOMCandidateElement],
        target_bbox: Tuple[float, float, float, float] = (240.0, 160.0, 220.0, 38.0),
        semantic_hint: str = "",
    ) -> Dict[str, Any]:
        click_info = self.human_click(
            selector, candidates, target_bbox=target_bbox, semantic_hint=semantic_hint
        )
        plan = self.typos.generate_human_keystroke_plan(text, seed=self.seed)
        final_text = self.typos.reconstruct_final_text(plan)
        return {
            "action": "fill",
            "requested_selector": selector,
            "healed_selector": click_info["healed_selector"],
            "resolution_strategy": click_info.get("resolution_strategy", "UNKNOWN"),
            "intended_text": text,
            "reconstructed_text": final_text,
            "keystroke_events_count": len(plan),
            "total_typing_duration_ms": plan[-1]["timestamp_ms"] if plan else 0,
        }

    def human_scroll(self, total_delta_y: float = 900.0) -> Dict[str, Any]:
        session_events = self.scroller.generate_reading_scroll_session(total_delta_y=total_delta_y, seed=self.seed)
        return {
            "action": "scroll",
            "scroll_events_count": len(session_events),
            "total_scrolled_px": round(sum(e["delta_y"] for e in session_events), 2),
            "scroll_speed_variance": compute_scroll_speed_variance(session_events),
        }

