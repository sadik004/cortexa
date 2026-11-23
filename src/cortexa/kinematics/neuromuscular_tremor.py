from __future__ import annotations





import math

import random

from dataclasses import dataclass

from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field





class TremorConfig(BaseModel):

    min_freq_hz: float = Field(default=8.0, ge=5.0, le=10.0)

    max_freq_hz: float = Field(default=12.0, ge=10.0, le=15.0)

    k_sdn: float = Field(default=0.015, ge=0.001, le=0.1)

    baseline_variance: float = Field(default=0.25, ge=0.01, le=2.0)





@dataclass

class TrajectoryPoint:

    x: float

    y: float

    timestamp_ms: float





class NeuromuscularTremorEngine:

    """Harris-Wolpert (1998) signal-dependent noise (SDN) & 8-12 Hz motor unit tremor synthesizer."""





    def __init__(self, config: TremorConfig | None = None, seed: int = 11601) -> None:

        self.config = config or TremorConfig()

        self._rng = random.Random(seed)





    def inject_tremor(self, trajectory: List[TrajectoryPoint]) -> List[TrajectoryPoint]:

        # [AI_SLOT_START: HARRIS_WOLPERT_SDN_TREMOR]

        if not trajectory:

            return []

        if len(trajectory) == 1:

            p0 = trajectory[0]

            amp0 = math.sqrt(self.config.baseline_variance)

            phase0 = self._rng.uniform(0.0, 2.0 * math.pi)

            dx0 = max(-4.5, min(4.5, amp0 * math.sin(phase0)))

            dy0 = max(-4.5, min(4.5, amp0 * math.cos(phase0)))

            return [TrajectoryPoint(x=p0.x + dx0, y=p0.y + dy0, timestamp_ms=p0.timestamp_ms)]





        freq_x = self._rng.uniform(self.config.min_freq_hz, self.config.max_freq_hz)

        freq_y = self._rng.uniform(self.config.min_freq_hz, self.config.max_freq_hz)

        phase_x = self._rng.uniform(0.0, 2.0 * math.pi)

        phase_y = self._rng.uniform(0.0, 2.0 * math.pi) + (math.pi / 3.0)





        perturbed: List[TrajectoryPoint] = []

        for idx, pt in enumerate(trajectory):

            if idx == 0:

                prev_pt = trajectory[0]

                next_pt = trajectory[1]

                dt_ms = max(1.0, abs(next_pt.timestamp_ms - prev_pt.timestamp_ms))

                dist_px = math.hypot(next_pt.x - prev_pt.x, next_pt.y - prev_pt.y)

            else:

                prev_pt = trajectory[idx - 1]

                dt_ms = max(1.0, abs(pt.timestamp_ms - prev_pt.timestamp_ms))

                dist_px = math.hypot(pt.x - prev_pt.x, pt.y - prev_pt.y)





            velocity_px_per_ms = dist_px / dt_ms

            # Scale velocity into physiological regime where ||v|| in px/10ms drives SDN variance

            v_scaled = velocity_px_per_ms * 10.0

            sdn_variance = (self.config.k_sdn * (v_scaled ** 2)) + self.config.baseline_variance

            amplitude = math.sqrt(max(1e-6, sdn_variance))





            t_sec = pt.timestamp_ms / 1000.0

            osc_x = math.sin(2.0 * math.pi * freq_x * t_sec + phase_x)

            osc_y = math.cos(2.0 * math.pi * freq_y * t_sec + phase_y)

            white_x = self._rng.gauss(0.0, math.sqrt(self.config.baseline_variance) * 0.15)

            white_y = self._rng.gauss(0.0, math.sqrt(self.config.baseline_variance) * 0.15)





            taper = (

                0.0

                if (idx == 0 or idx == len(trajectory) - 1)

                else math.sin(math.pi * (idx / max(1, len(trajectory) - 1)))

            )

            dx = max(-4.8, min(4.8, (amplitude * osc_x) + white_x)) * taper

            dy = max(-4.8, min(4.8, (amplitude * osc_y) + white_y)) * taper

            if 0 < idx < len(trajectory) - 1 and abs(dx) < 1e-6 and abs(dy) < 1e-6:

                dx = 0.05 * math.sqrt(self.config.baseline_variance) * taper





            perturbed.append(

                TrajectoryPoint(

                    x=pt.x + dx,

                    y=pt.y + dy,

                    timestamp_ms=pt.timestamp_ms,

                )

            )

        return perturbed

        # [AI_SLOT_END: HARRIS_WOLPERT_SDN_TREMOR]

class CostelloSaccadicBezierEngine:

    """Costello two-phase saccadic cubic Bezier trajectory (80% ballistic, 20% micro-corrective hook) with O-U tremor."""





    def __init__(self, seed: int = 42) -> None:

        self._rng = random.Random(seed)





    def generate_saccadic_bezier(

        self,

        start: Tuple[float, float],

        end: Tuple[float, float],

        steps: int = 30,

    ) -> List[TrajectoryPoint]:

        n = max(4, int(steps))

        dx = end[0] - start[0]

        dy = end[1] - start[1]

        dist = math.hypot(dx, dy)

        overshoot_px = min(25.0, max(3.0, dist * 0.045))

        angle = math.atan2(dy, dx)

        over_x = end[0] + math.cos(angle) * overshoot_px

        over_y = end[1] + math.sin(angle) * overshoot_px





        ballistic_steps = max(2, int(round(n * 0.80)))

        corr_steps = max(2, n - ballistic_steps)

        ou_x, ou_y = 0.0, 0.0

        theta, sigma = 0.35, 0.85

        pts: List[TrajectoryPoint] = []





        for i in range(ballistic_steps):

            t = i / float(max(1, ballistic_steps - 1))

            s = (10.0 * (t ** 3)) - (15.0 * (t ** 4)) + (6.0 * (t ** 5))

            env = math.sin(math.pi * t)

            ou_x += -theta * ou_x + sigma * self._rng.gauss(0.0, 1.0) * env

            ou_y += -theta * ou_y + sigma * self._rng.gauss(0.0, 1.0) * env

            pts.append(

                TrajectoryPoint(

                    x=start[0] + (over_x - start[0]) * s + ou_x,

                    y=start[1] + (over_y - start[1]) * s + ou_y,

                    timestamp_ms=float(i * 8),

                )

            )





        for j in range(corr_steps):

            t = (j + 1) / float(corr_steps)

            pts.append(

                TrajectoryPoint(

                    x=over_x + (end[0] - over_x) * t,

                    y=over_y + (end[1] - over_y) * t,

                    timestamp_ms=float((ballistic_steps + j) * 8),

                )

            )

        return pts


MousePoint = TrajectoryPoint


def generate_pre_click_stream(
    start: Tuple[float, float] = (0.0, 0.0),
    end: Optional[Tuple[float, float]] = None,
    steps: int = 25,
    seed: Optional[int] = None,
    *,
    target: Optional[Tuple[float, float]] = None,
) -> List[Dict[str, Any]]:
    """Generates a pre-click human pointer stream using PreClickStreamGenerator."""
    from cortexa.kinematics.pre_click_stream import PreClickStreamGenerator

    dest = target if target is not None else (end if end is not None else (100.0, 100.0))
    return PreClickStreamGenerator(seed=seed).generate_pre_click_stream(
        start=start,
        end=dest,
        steps=max(4, int(steps)),
    )
