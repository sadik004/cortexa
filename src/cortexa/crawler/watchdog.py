"""Closed-Loop Anti-Windup Chromium Memory PID Controller & UI-Trace Telemetry Watchdog."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Sequence


@dataclass(frozen=True)
class UITraceMetrics:
    click_top_frac: float
    link_click_ratio: float
    scroll_to_click_ratio: float
    teleport_click_ratio: float
    mean_screen_frame_ms: float
    passes_human_profile: bool


class ChromiumMemoryPIDController:
    """Closed-loop PID controller with integral anti-windup for Chromium RSS memory governance."""

    def __init__(
        self,
        target_mb: float = 512.0,
        kp: float = 0.65,
        ki: float = 0.08,
        kd: float = 0.15,
        integral_limit: float = 500.0,
    ) -> None:
        self.target_mb = float(target_mb)
        self.kp = float(kp)
        self.ki = float(ki)
        self.kd = float(kd)
        self.integral_limit = float(integral_limit)
        self._integral = 0.0
        self._prev_error = 0.0
        self._first_run = True

    def compute_correction(self, current_usage_mb: float, dt: float = 1.0) -> Dict[str, Any]:
        # [AI_SLOT_START: COMPUTE_ANTI_WINDUP_PID_MEMORY_CORRECTION]
        dt_safe = max(1e-3, float(dt))
        error_mb = round(float(current_usage_mb) - self.target_mb, 4)
        self._integral = max(-self.integral_limit, min(self.integral_limit, self._integral + error_mb * dt_safe))
        
        # Derivative Kick Protection (arXiv:2406.07647 & industrial PID control):
        # Bypasses derivative on the initial step to prevent artificial control kick from 0.0 baseline
        if self._first_run:
            derivative = 0.0
            self._first_run = False
        else:
            derivative = (error_mb - self._prev_error) / dt_safe
        self._prev_error = error_mb

        raw_signal = (self.kp * error_mb) + (self.ki * self._integral) + (self.kd * derivative)
        intensity_pct = round(max(0.0, min(100.0, raw_signal)), 2)

        if error_mb <= 0:
            action = "MAINTAIN_POOL"
        elif intensity_pct >= 60.0:
            action = "HARD_ROTATE_CONTEXT"
        else:
            action = "TRIM_IDLE_PAGES"

        return {
            "current_usage_mb": float(current_usage_mb),
            "target_mb": self.target_mb,
            "error_mb": error_mb,
            "correction_intensity_pct": intensity_pct,
            "should_rotate": bool(error_mb > 0 and intensity_pct >= 25.0),
            "action": action,
        }
        # [AI_SLOT_END: COMPUTE_ANTI_WINDUP_PID_MEMORY_CORRECTION]


class UITraceTelemetryVerifier:
    """Audits browser UI interaction traces against DataDome Appendix C (arXiv:2406.07647)."""

    def __init__(self, viewport_height: int = 768) -> None:
        self.viewport_height = max(100, int(viewport_height))

    def evaluate_trace(self, events: Sequence[Dict[str, Any]]) -> UITraceMetrics:
        # [AI_SLOT_START: EVALUATE_UI_TRACE_BIOMECHANICAL_RATIOS]
        clicks = [e for e in events if e.get("type") == "click"]
        scrolls = [e for e in events if e.get("type") == "scroll"]
        moves = [e for e in events if e.get("type") == "mousemove"]

        n_clicks = len(clicks)
        if n_clicks == 0:
            return UITraceMetrics(0.0, 0.0, float(len(scrolls)), 0.0, 24.0, True)

        top_thresh = 0.25 * self.viewport_height
        top_clicks = sum(1 for c in clicks if float(c.get("y", 500.0)) < top_thresh)
        link_clicks = sum(1 for c in clicks if c.get("has_href", False))

        teleports = 0
        for c in clicks:
            c_ts = float(c.get("timestamp_ms", c.get("t_ms", 0.0)))
            has_c_xy = ("x" in c and "y" in c)
            has_move = any(
                0.0 <= (c_ts - float(m.get("timestamp_ms", m.get("t_ms", -9999.0)))) <= 500.0
                and (
                    not (has_c_xy and "x" in m and "y" in m)
                    or math.hypot(float(c["x"]) - float(m["x"]), float(c["y"]) - float(m["y"])) <= 150.0
                )
                for m in moves
            )
            if not has_move:
                teleports += 1

        frames = [float(e.get("screen_frame_ms", 24.0)) for e in events if "screen_frame_ms" in e]
        mean_frame = sum(frames) / len(frames) if frames else 24.0

        click_top_frac = round(top_clicks / n_clicks, 4)
        link_ratio = round(link_clicks / n_clicks, 4)
        scroll_ratio = round(len(scrolls) / n_clicks, 4)
        teleport_ratio = round(teleports / n_clicks, 4)
        passes = (teleport_ratio == 0.0) and (scroll_ratio >= 0.2) and (mean_frame >= 20.0)

        return UITraceMetrics(
            click_top_frac=click_top_frac,
            link_click_ratio=link_ratio,
            scroll_to_click_ratio=scroll_ratio,
            teleport_click_ratio=teleport_ratio,
            mean_screen_frame_ms=round(mean_frame, 2),
            passes_human_profile=passes,
        )
        # [AI_SLOT_END: EVALUATE_UI_TRACE_BIOMECHANICAL_RATIOS]

