"""Newtonian Inertial Mouse-Wheel & Trackpad Scroll Kinematics Engine."""
from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Sequence


class NewtonianScrollEngine:
    """Generates inertial wheel scroll bursts with friction decay and reading pauses."""

    def __init__(self, friction_lambda: float = 1.4, seed: Optional[int] = None) -> None:
        if friction_lambda <= 0.0:
            raise ValueError("friction_lambda must be positive")
        self.friction_lambda = float(friction_lambda)
        self.seed = seed

    def generate_wheel_burst(
        self,
        delta_y: float = 400.0,
        steps: int = 18,
        seed: Optional[int] = None,
        start_time_ms: float = 0.0,
    ) -> List[Dict[str, float]]:
        use_seed = seed if seed is not None else self.seed
        rng = random.Random(use_seed)
        n = max(3, int(steps))
        weights: List[float] = []
        sin = math.sin
        exp = math.exp
        pi = math.pi
        fl = self.friction_lambda
        uniform = rng.uniform

        for i in range(n):
            tau = i / (n - 1)
            w = sin(pi * tau) * exp(-fl * tau) * uniform(0.82, 1.18) + 0.05
            weights.append(w)
        total_w = sum(weights) or 1.0

        events: List[Dict[str, float]] = []
        t_ms = float(start_time_ms)
        f_delta_y = float(delta_y)

        for i, w in enumerate(weights):
            dy = (w / total_w) * f_delta_y
            dt = uniform(8.0, 22.0)
            t_ms += dt
            speed = abs(dy) / (dt / 1000.0)
            events.append({
                "step": float(i),
                "delta_y": round(dy, 3),
                "dt_ms": round(dt, 2),
                "speed": round(speed, 2),
                "t_ms": round(t_ms, 2),
            })
        return events

    def generate_reading_scroll_session(
        self,
        total_delta_y: float = 1200.0,
        seed: Optional[int] = None,
    ) -> List[Dict[str, float]]:
        use_seed = seed if seed is not None else self.seed
        rng = random.Random(use_seed)
        remaining = abs(float(total_delta_y))
        sign = -1.0 if float(total_delta_y) < 0.0 else 1.0
        session: List[Dict[str, float]] = []
        t_ms = 0.0

        while remaining > 1e-3:
            chunk = min(remaining, rng.uniform(320.0, 520.0)) if remaining > 520.0 else remaining
            remaining -= chunk
            burst = self.generate_wheel_burst(
                delta_y=sign * chunk,
                steps=rng.randint(12, 18),
                seed=(rng.randint(1, 100_000) if use_seed is not None else None),
                start_time_ms=t_ms,
            )
            session.extend(burst)
            t_ms = burst[-1]["t_ms"]
            if remaining > 1e-3:
                t_ms += rng.uniform(180.0, 480.0)
        return session


def compute_scroll_speed_variance(scroll_events: Sequence[Dict[str, float]]) -> float:
    if len(scroll_events) < 2:
        return 0.0
    speeds = [float(ev.get("speed", abs(ev.get("delta_y", 0.0)))) for ev in scroll_events]
    mean_s = sum(speeds) / len(speeds)
    return round(sum((s - mean_s) ** 2 for s in speeds) / (len(speeds) - 1), 4)

