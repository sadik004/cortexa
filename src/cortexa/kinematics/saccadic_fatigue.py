"""Itti-Koch Saliency Fixation Planner, Two-Process Circadian Fatigue Model & DOM Telemetry Auditor."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from typing import Any, Dict, List, Optional, Sequence


@dataclass(frozen=True)
class SaliencyCandidate:
    element_id: str
    x: float
    y: float
    width: float
    height: float
    contrast_score: float = 0.7
    is_interactive: bool = True


@dataclass
class DOMEventRecord:
    event_type: str
    target_tag: str
    payload: Dict[str, Any] = field(default_factory=dict)
    timestamp_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class SaccadicAndFatigueModel:
    """Computes visual saliency fixation order and homeostatic/circadian neuromuscular fatigue multipliers."""

    def __init__(self, alpha_homeostatic: float = 0.35, beta_circadian: float = 0.20, tau_minutes: float = 90.0) -> None:
        self.alpha_homeostatic = float(alpha_homeostatic)
        self.beta_circadian = float(beta_circadian)
        self.tau_minutes = max(5.0, float(tau_minutes))

    def compute_fatigue_multiplier(self, active_minutes: float, local_hour: float = 14.0) -> float:
        t_min = max(0.0, float(active_minutes))
        s_term = self.alpha_homeostatic * (1.0 - math.exp(-t_min / self.tau_minutes))
        h = float(local_hour) % 24.0

        def _circ_dist(a: float, b: float) -> float:
            diff = abs(a - b) % 24.0
            return min(diff, 24.0 - diff)

        def _circ_wave(hr: float) -> float:
            night_peak = math.exp(-0.5 * (_circ_dist(hr, 3.5) / 2.8) ** 2)
            post_lunch_dip = 0.28 * math.exp(-0.5 * (_circ_dist(hr, 14.5) / 1.5) ** 2)
            morning_alertness = -0.15 * math.exp(-0.5 * (_circ_dist(hr, 10.0) / 2.0) ** 2)
            return night_peak + post_lunch_dip + morning_alertness

        # Anchor baseline at 14:00 so fresh baseline=1.0 while 10:00 < 14:30 < 03:30 in fatigue
        c_term = self.beta_circadian * (_circ_wave(h) - _circ_wave(14.0))
        mult = 1.0 + s_term + c_term
        return round(min(1.65, max(1.0, mult)), 4)

    def rank_saccadic_fixations(self, candidates: Sequence[SaliencyCandidate], top_k: int = 3) -> List[Dict[str, Any]]:
        scored: List[Dict[str, Any]] = []
        for cand in candidates:
            area = max(1.0, float(cand.width) * float(cand.height))
            area_norm = min(1.0, math.log10(area + 1.0) / 5.0)
            reading_bias = max(0.2, 1.0 - (float(cand.y) / 2400.0) * 0.4)
            interactive_bonus = 0.25 if cand.is_interactive else 0.0
            score = round((0.45 * float(cand.contrast_score) + 0.30 * area_norm + interactive_bonus) * reading_bias, 4)
            dwell_ms = round(110.0 + 160.0 * min(1.0, score), 2)
            scored.append({
                "element_id": cand.element_id,
                "x": round(cand.x + cand.width * 0.5, 2),
                "y": round(cand.y + cand.height * 0.5, 2),
                "saliency_score": score,
                "fixation_dwell_ms": dwell_ms,
            })
        scored.sort(key=lambda item: item["saliency_score"], reverse=True)
        return scored[: max(1, int(top_k))]


class DOMTelemetryAuditor:
    """Collects DOM interaction events and verifies strict chronological monotonicity."""

    def __init__(self) -> None:
        self.events: List[DOMEventRecord] = []

    def record_event(
        self,
        event_type: str,
        target_tag: str,
        payload: Optional[Dict[str, Any]] = None,
        timestamp_ms: float = 0.0,
    ) -> DOMEventRecord:
        rec = DOMEventRecord(
            event_type=str(event_type),
            target_tag=str(target_tag),
            payload=dict(payload or {}),
            timestamp_ms=float(timestamp_ms),
        )
        self.events.append(rec)
        return rec

    def audit(self) -> Dict[str, Any]:
        anomalies = 0
        for i in range(1, len(self.events)):
            if self.events[i].timestamp_ms <= self.events[i - 1].timestamp_ms:
                anomalies += 1
        return {
            "total_events": len(self.events),
            "anomalies_detected": anomalies,
            "status": "PASSED" if anomalies == 0 else "FAILED",
        }

