"""Ornstein-Uhlenbeck Mean-Reverting Stochastic Tremor with 8-12 Hz Motor-Unit Harmonics."""
from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Sequence, Tuple

from cortexa.kinematics.mouse_trajectory import TrajectoryPoint


_ENVELOPE_LUT_CACHE: Dict[int, List[float]] = {}


def _get_envelope_lut(n: int) -> List[float]:
    lut = _ENVELOPE_LUT_CACHE.get(n)
    if lut is None:
        inv = 1.0 / (n - 1)
        pi = math.pi
        lut = [math.sin(pi * i * inv) for i in range(n)]
        _ENVELOPE_LUT_CACHE[n] = lut
    return lut


class PhysiologicalTremorEngine:
    """Superimposes 8-12 Hz neuromuscular tremor and Ornstein-Uhlenbeck drift onto trajectories."""

    def __init__(
        self,
        theta: float = 0.35,
        sigma: float = 0.75,
        tremor_hz: float = 10.0,
        harmonic_amp_px: float = 0.42,
        seed: Optional[int] = None,
    ) -> None:
        if not (8.0 <= float(tremor_hz) <= 12.0):
            raise ValueError("tremor_hz must be within the human physiological 8.0-12.0 Hz band")
        self.theta = float(theta)
        self.sigma = float(sigma)
        self.tremor_hz = float(tremor_hz)
        self.harmonic_amp_px = float(harmonic_amp_px)
        self.seed = seed
        self._rng = random.Random(seed)

    def generate_tremor_offsets(
        self,
        timestamps_s: Sequence[float],
        seed: Optional[int] = None,
    ) -> List[Tuple[float, float]]:
        n = len(timestamps_s)
        if n == 0:
            return []
        if n == 1:
            return [(0.0, 0.0)]
        rng = self._rng if seed is None else random.Random(seed)
        ou_x, ou_y = 0.0, 0.0
        two_pi = 2.0 * math.pi
        rf = rng.random
        phase_x = rf() * two_pi
        phase_y = rf() * two_pi
        omega = two_pi * self.tremor_hz
        sin = math.sin
        cos = math.cos
        log = math.log
        sqrt = math.sqrt
        exp = math.exp
        theta = self.theta
        two_theta = 2.0 * theta if 2.0 * theta > 1e-12 else 1e-12
        sigma = self.sigma
        amp = self.harmonic_amp_px
        offsets: List[Tuple[float, float]] = [(0.0, 0.0)] * n
        env_lut = _get_envelope_lut(n)
        t_seq = [pt.t_sec for pt in timestamps_s] if hasattr(timestamps_s[0], "t_sec") else timestamps_s

        prev_t = float(t_seq[0])
        last_dt = -1.0
        decay = 0.0
        diff_std = 0.0

        for i in range(1, n - 1):
            t_sec = float(t_seq[i])
            raw_dt = t_sec - prev_t
            if raw_dt < 0.0:
                raw_dt = -raw_dt
            dt_i = raw_dt if raw_dt > 1e-6 else 1e-6
            prev_t = t_sec
            dt_diff = dt_i - last_dt
            if dt_diff < 0.0:
                dt_diff = -dt_diff
            if dt_diff > 1e-9:
                last_dt = dt_i
                decay = exp(-theta * dt_i)
                diff_std = sigma * sqrt((1.0 - decay * decay) / two_theta)
            u1 = rf()
            if u1 < 1e-12:
                u1 = 1e-12
            mag = diff_std * sqrt(-2.0 * log(u1))
            ang = two_pi * rf()
            ou_x = ou_x * decay + mag * cos(ang)
            ou_y = ou_y * decay + mag * sin(ang)
            wt = omega * t_sec
            env = env_lut[i]
            offsets[i] = (
                (ou_x + amp * sin(wt + phase_x)) * env,
                (ou_y + amp * cos(wt + phase_y)) * env,
            )

        return offsets

    def apply_to_trajectory(
        self,
        trajectory: Sequence[TrajectoryPoint],
        seed: Optional[int] = None,
    ) -> List[TrajectoryPoint]:
        if not trajectory:
            return []
        offsets = self.generate_tremor_offsets([pt.t_sec for pt in trajectory], seed=seed)
        return [
            TrajectoryPoint(
                x=pt.x + ox,
                y=pt.y + oy,
                t_sec=pt.t_sec,
                phase=pt.phase,
            )
            for pt, (ox, oy) in zip(trajectory, offsets)
        ]
