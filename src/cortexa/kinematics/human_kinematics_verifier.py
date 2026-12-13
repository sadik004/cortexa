"""Pure-stdlib human-kinematics timing, overshoot, and telemetry verification suite.

Implements Web Gemini's Fitts's Law, log-normal step timing, overshoot
micro-submovements, and mathematical verification metrics (Fitts R^2,
velocity bell-curve ratio, straightness index, and dt Shannon entropy).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import os
import random
from typing import Optional, Sequence

Point3D = tuple[float, float, float]  # (x_px, y_px, t_ms)

_FITTS_A_MS = 110.0
_FITTS_B_MS = 135.0
_MIN_STEPS = 14
_MAX_STEPS = 65
_OVERSHOOT_ID_THRESHOLD = 3.5
_OVERSHOOT_PROBABILITY = 0.30


def create_session_rng() -> random.Random:
    """Create a persistent per-session RNG seeded from OS entropy."""
    return random.Random(int.from_bytes(os.urandom(32), "big"))


def human_pause_s(
    mean_ms: float,
    sigma: float,
    rng: random.Random,
    *,
    min_ms: float = 20.0,
    max_ms: Optional[float] = None,
) -> float:
    """Sample a right-skewed log-normal pause duration in seconds."""
    safe_mean = max(float(mean_ms), 1.0)
    safe_sigma = max(float(sigma), 0.05)
    mu = math.log(safe_mean) - 0.5 * (safe_sigma ** 2)
    sample_ms = rng.lognormvariate(mu, safe_sigma)
    if sample_ms < min_ms:
        sample_ms = min_ms
    if max_ms is not None and sample_ms > max_ms:
        sample_ms = max_ms
    return sample_ms / 1000.0


def shannon_index_of_difficulty(distance_px: float, target_width_px: float) -> float:
    """Compute MacKenzie (1992) Shannon Index of Difficulty ID = log2(1 + D/W)."""
    d = max(float(distance_px), 0.0)
    w = max(float(target_width_px), 4.0)
    return math.log2(1.0 + (d / w))


def fitts_steps_and_delays(
    distance_px: float,
    target_width_px: float,
    rng: random.Random,
    *,
    mean_step_ms: float = 12.5,
) -> tuple[int, list[float]]:
    """Return (steps, per_step_delays_s) following Fitts's Law and log-normal dt."""
    id_bits = shannon_index_of_difficulty(distance_px, target_width_px)
    mt_ms = (_FITTS_A_MS + _FITTS_B_MS * id_bits) * rng.uniform(0.92, 1.08)
    steps = max(_MIN_STEPS, min(_MAX_STEPS, int(round(mt_ms / max(mean_step_ms, 6.0)))))

    # Sample positive log-normal weights with mild polling jitter, then scale sum to mt_ms
    weights = [rng.lognormvariate(0.0, 0.14) for _ in range(steps)]
    w_sum = sum(weights) or 1.0
    delays_s = [max(0.004, (mt_ms * (w / w_sum)) / 1000.0) for w in weights]
    return steps, delays_s


def overshoot_waypoint(
    x0: float,
    y0: float,
    tx: float,
    ty: float,
    target_width_px: float,
    rng: random.Random,
) -> Optional[tuple[float, float, float]]:
    """Return (ox, oy, correction_pause_s) when ID > 3.5 triggers an overshoot."""
    dist = math.hypot(tx - x0, ty - y0)
    if dist < 25.0:
        return None
    id_bits = shannon_index_of_difficulty(dist, target_width_px)
    if id_bits <= _OVERSHOOT_ID_THRESHOLD or rng.random() >= _OVERSHOOT_PROBABILITY:
        return None

    ux = (tx - x0) / dist
    uy = (ty - y0) / dist
    overshoot_px = rng.uniform(4.0, 14.0)
    lat_jitter = rng.uniform(-3.0, 3.0)
    ox = tx + ux * overshoot_px - uy * lat_jitter
    oy = ty + uy * overshoot_px + ux * lat_jitter
    corr_pause_s = human_pause_s(125.0, 0.25, rng, min_ms=80.0, max_ms=210.0)
    return ox, oy, corr_pause_s


@dataclass(frozen=True)
class MoveTelemetry:
    """Single recorded pointer trajectory with target difficulty."""

    distance_px: float
    target_width_px: float
    points: Sequence[Point3D]


@dataclass(frozen=True)
class KinematicsProofReport:
    """Mathematical verification metrics for human-likeness."""

    moves_analyzed: int
    fitts_r2: float
    fitts_slope_ms_per_bit: float
    bell_velocity_peak_ratio: float
    straightness_index: float
    dt_entropy_bits: float
    passed: bool


class HumanTelemetryVerifier:
    """Verify recorded (x, y, t_ms) mouse trajectories against motor-control laws."""

    @staticmethod
    def _ols_r2_and_slope(xs: Sequence[float], ys: Sequence[float]) -> tuple[float, float]:
        n = len(xs)
        if n < 2:
            return 0.0, 0.0
        mx = sum(xs) / n
        my = sum(ys) / n
        sxx = sum((x - mx) ** 2 for x in xs)
        syy = sum((y - my) ** 2 for y in ys)
        sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        if sxx <= 1e-12 or syy <= 1e-12:
            return 0.0, 0.0
        slope = sxy / sxx
        r = sxy / math.sqrt(sxx * syy)
        return r * r, slope

    @staticmethod
    def _shannon_entropy_bits(values: Sequence[float], bins: int = 12) -> float:
        if len(values) < 2:
            return 0.0
        lo, hi = min(values), max(values)
        if hi - lo <= 1e-9:
            return 0.0
        counts = [0] * bins
        span = hi - lo
        for v in values:
            idx = min(bins - 1, int(((v - lo) / span) * bins))
            counts[idx] += 1
        total = len(values)
        ent = 0.0
        for c in counts:
            if c > 0:
                p = c / total
                ent -= p * math.log2(p)
        return ent

    def verify(self, moves: Sequence[MoveTelemetry]) -> KinematicsProofReport:
        ids: list[float] = []
        mts: list[float] = []
        vel_ratios: list[float] = []
        straight_ratios: list[float] = []
        all_dts: list[float] = []

        for m in moves:
            pts = m.points
            if len(pts) < 4:
                continue
            mt_ms = max(1.0, pts[-1][2] - pts[0][2])
            ids.append(shannon_index_of_difficulty(m.distance_px, m.target_width_px))
            mts.append(mt_ms)

            seg_lens: list[float] = []
            seg_vels: list[float] = []
            for i in range(len(pts) - 1):
                dx = pts[i + 1][0] - pts[i][0]
                dy = pts[i + 1][1] - pts[i][1]
                dt = max(0.5, pts[i + 1][2] - pts[i][2])
                ds = math.hypot(dx, dy)
                seg_lens.append(ds)
                seg_vels.append(ds / dt)
                all_dts.append(dt)

            chord = max(1.0, math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]))
            straight_ratios.append(sum(seg_lens) / chord)
            v_mean = sum(seg_vels) / len(seg_vels)
            if v_mean > 1e-9:
                vel_ratios.append(max(seg_vels) / v_mean)

        r2, slope = self._ols_r2_and_slope(ids, mts)
        mean_vel_ratio = sum(vel_ratios) / len(vel_ratios) if vel_ratios else 0.0
        mean_straight = sum(straight_ratios) / len(straight_ratios) if straight_ratios else 0.0
        dt_ent = self._shannon_entropy_bits(all_dts)

        passed = (
            len(ids) >= 10
            and r2 >= 0.85
            and slope > 0.0
            and 1.40 <= mean_vel_ratio <= 2.90
            and 1.02 <= mean_straight <= 1.35
            and dt_ent >= 2.50
        )
        return KinematicsProofReport(
            moves_analyzed=len(ids),
            fitts_r2=round(r2, 4),
            fitts_slope_ms_per_bit=round(slope, 2),
            bell_velocity_peak_ratio=round(mean_vel_ratio, 3),
            straightness_index=round(mean_straight, 4),
            dt_entropy_bits=round(dt_ent, 3),
            passed=passed,
        )
