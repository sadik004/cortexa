"""Plamondon Sigma-Lognormal Neuromuscular Velocity Profile Engine."""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Dict, List, Optional, Sequence


@dataclass(frozen=True)
class LognormalStrokeSpec:
    amplitude: float = 1.0
    t0: float = 0.04
    mu: float = -0.80
    sigma: float = 0.45


class SigmaLognormalMotor:
    """Computes human neuromuscular velocity impulses and normalized progress profiles."""

    def __init__(self, mu: float = -0.80, sigma: float = 0.45, t0: float = 0.04) -> None:
        if sigma <= 0.0:
            raise ValueError("sigma must be strictly positive")
        self.mu = float(mu)
        self.sigma = float(sigma)
        self.t0 = float(t0)

    def compute_velocity(self, t: float) -> float:
        dt = float(t) - self.t0
        if dt <= 1e-6:
            return 0.0
        z = (math.log(dt) - self.mu) / self.sigma
        coeff = 1.0 / (dt * self.sigma * math.sqrt(2.0 * math.pi))
        return coeff * math.exp(-0.5 * z * z)

    def compute_multistroke_velocity(
        self,
        t: float,
        strokes: Optional[Sequence[LognormalStrokeSpec]] = None,
    ) -> float:
        if not strokes:
            return self.compute_velocity(t)
        total_v = 0.0
        for st in strokes:
            dt = float(t) - float(st.t0)
            if dt <= 1e-6 or st.sigma <= 0.0 or st.amplitude <= 0.0:
                continue
            z = (math.log(dt) - float(st.mu)) / float(st.sigma)
            coeff = float(st.amplitude) / (dt * float(st.sigma) * math.sqrt(2.0 * math.pi))
            total_v += coeff * math.exp(-0.5 * z * z)
        return total_v

    def generate_cumulative_profile(
        self,
        steps: int = 30,
        duration_s: float = 0.45,
        strokes: Optional[Sequence[LognormalStrokeSpec]] = None,
    ) -> List[float]:
        n = max(2, int(steps))
        dur = max(0.05, float(duration_s))
        sqrt2 = math.sqrt(2.0)
        raw_disp: List[float] = []
        active_strokes = (
            list(strokes)
            if strokes
            else [LognormalStrokeSpec(amplitude=1.0, t0=self.t0, mu=self.mu, sigma=self.sigma)]
        )
        for i in range(n):
            t_s = self.t0 + (i / float(n - 1)) * dur
            disp = 0.0
            for st in active_strokes:
                dt_st = float(t_s) - float(st.t0)
                if dt_st > 1e-9 and st.sigma > 0.0 and st.amplitude > 0.0:
                    z = (math.log(dt_st) - float(st.mu)) / (float(st.sigma) * sqrt2)
                    disp += float(st.amplitude) * 0.5 * (1.0 + math.erf(z))
            raw_disp.append(disp)
        total = raw_disp[-1]
        if total <= 1e-12:
            return [round(i / (n - 1), 6) for i in range(n)]
        normed = [round(c / total, 6) for c in raw_disp]
        normed[0] = 0.0
        normed[-1] = 1.0
        return normed

    def analyze_kinematic_asymmetry(self, steps: int = 40, duration_s: float = 0.50) -> Dict[str, float]:
        n = max(5, int(steps))
        dur = max(0.05, float(duration_s))
        vels = [self.compute_velocity(self.t0 + (i / (n - 1)) * dur) for i in range(n)]
        peak_v = max(vels)
        peak_idx = vels.index(peak_v)
        peak_ratio = peak_idx / (n - 1)
        z_end = (math.log(dur) - self.mu) / (max(1e-6, self.sigma) * math.sqrt(2.0))
        final_disp = 0.5 * (1.0 + math.erf(z_end))
        return {
            "peak_velocity": round(peak_v, 4),
            "peak_time_ratio": round(peak_ratio, 4),
            "is_right_skewed": 1.0 if 0.05 <= peak_ratio < 0.50 else 0.0,
            "final_displacement": round(final_disp, 6),
        }
