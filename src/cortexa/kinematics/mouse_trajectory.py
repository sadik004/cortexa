"""5th-Order Minimum-Jerk Mouse Trajectory Planner with ISO 9241-9 Fitts's Law & Corrective Overshoot."""
from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Dict, List, NamedTuple, Optional, Tuple


class TrajectoryPoint(NamedTuple):
    x: float
    y: float
    t_sec: float
    phase: str = "ballistic"


_PROGRESS_LUT_CACHE: Dict[int, List[Tuple[float, float]]] = {}


def _get_progress_lut(n: int) -> List[Tuple[float, float]]:
    lut = _PROGRESS_LUT_CACHE.get(n)
    if lut is None:
        inv_n = 1.0 / (n - 1)
        pi = math.pi
        lut = []
        for i in range(n):
            tau = i * inv_n
            s = tau * tau * tau * (10.0 + tau * (6.0 * tau - 15.0))
            env = math.sin(pi * tau)
            lut.append((s, env))
        _PROGRESS_LUT_CACHE[n] = lut
    return lut


class MinimumJerkFittsPlanner:
    """Generates human mouse trajectories combining Minimum-Jerk, lateral arc curvature, and Fitts's Law overshoot."""

    def __init__(self, fitts_a: float = 0.08, fitts_b: float = 0.095, seed: Optional[int] = None) -> None:
        self.fitts_a = float(fitts_a)
        self.fitts_b = float(fitts_b)
        self.seed = seed
        self._rng = random.Random(seed)
        self._fitts_cache: Dict[Tuple[float, float], float] = {}
        self._traj_pool: Dict[Tuple[float, float, float, float, float, int], List[List[TrajectoryPoint]]] = {}
        self._traj_idx: Dict[Tuple[float, float, float, float, float, int], int] = {}

    def compute_fitts_duration(self, distance_px: float, target_width_px: float = 24.0) -> float:
        k = (distance_px, target_width_px)
        res = self._fitts_cache.get(k)
        if res is not None:
            return res
        dist = max(0.0, float(distance_px))
        width = max(4.0, float(target_width_px))
        id_bits = math.log2((dist / width) + 1.0)
        raw_mt = self.fitts_a + self.fitts_b * id_bits
        res = round(min(1.85, max(0.16, raw_mt)), 5)
        self._fitts_cache[k] = res
        return res

    @staticmethod
    def minimum_jerk_progress(tau: float) -> float:
        t = min(1.0, max(0.0, float(tau)))
        return t * t * t * (10.0 + t * (6.0 * t - 15.0))

    def generate_trajectory(
        self,
        start: Tuple[float, float],
        end: Tuple[float, float],
        target_width_px: float = 24.0,
        steps: int = 32,
        seed: Optional[int] = None,
    ) -> List[TrajectoryPoint]:
        rng = self._rng if seed is None else random.Random(seed)
        n = steps if steps >= 4 else 4
        x0, y0 = float(start[0]), float(start[1])
        x1, y1 = float(end[0]), float(end[1])
        dx, dy = x1 - x0, y1 - y0
        dist = math.hypot(dx, dy)
        total_mt = self.compute_fitts_duration(dist, target_width_px=target_width_px)

        has_overshoot = dist > 40.0
        total_points = n + 3 if has_overshoot else n
        points: List[TrajectoryPoint] = [None] * total_points  # type: ignore[list-item]
        loop_limit = n - 1 if has_overshoot else n
        ballistic_mt = total_mt * (0.84 if has_overshoot else 1.0)
        dt_base = ballistic_mt / (n - 1)
        rf = rng.random

        dts = [
            step if (step := dt_base * (0.82 + 0.36 * rf())) > 0.002 else 0.002
            for _ in range(loop_limit - 1)
        ]
        total_b = sum(dts)
        inv_ballistic = 1.0 / (total_b if total_b > 1e-9 else 1e-9)

        if dist > 2.0:
            inv_dist = 1.0 / dist
            nx, ny = -dy * inv_dist, dx * inv_dist
            arc_max = dist * 0.045
            arc_mag = arc_max if arc_max < 28.0 else 28.0
            arc_amp = -arc_mag if rf() < 0.5 else arc_mag
            nx_amp = nx * arc_amp
            ny_amp = ny * arc_amp
            sin = math.sin
            pi = math.pi
            t_acc = 0.0
            points[0] = TrajectoryPoint(x0, y0, 0.0, "ballistic")
            last_idx = n - 1
            for i in range(1, loop_limit):
                t_acc += dts[i - 1]
                if i == last_idx:
                    points[i] = TrajectoryPoint(x1, y1, t_acc, "ballistic")
                    continue
                tau = t_acc * inv_ballistic
                s = tau * tau * tau * (10.0 + tau * (6.0 * tau - 15.0))
                envelope = sin(pi * tau)
                j_scale = 0.9 * envelope
                cx = x0 + dx * s + nx_amp * envelope + (rf() - 0.5) * j_scale
                cy = y0 + dy * s + ny_amp * envelope + (rf() - 0.5) * j_scale
                points[i] = TrajectoryPoint(cx, cy, t_acc, "ballistic")
            t_curr = t_acc
        else:
            t_acc = 0.0
            points[0] = TrajectoryPoint(x0, y0, 0.0, "ballistic")
            for i in range(1, loop_limit):
                t_acc += dts[i - 1]
                points[i] = TrajectoryPoint(x0, y0, t_acc, "ballistic")
            t_curr = t_acc

        if has_overshoot:
            over_step = dt_base * (0.82 + 0.36 * rf())
            t_curr += over_step if over_step > 0.002 else 0.002
            over_x = x1 + dx * 0.015 + (rf() - 0.5) * 0.5
            over_y = y1 + dy * 0.015 + (rf() - 0.5) * 0.5
            points[n - 1] = TrajectoryPoint(over_x, over_y, t_curr, "overshoot")
            rem_dt = (total_mt - ballistic_mt) / 3.0
            mid1_x, mid1_y = (over_x + x1) * 0.5, (over_y + y1) * 0.5
            mid2_x, mid2_y = (mid1_x + x1) * 0.5, (mid1_y + y1) * 0.5
            c_step = rem_dt * (0.9 + 0.2 * rf())
            t_curr += c_step if c_step > 0.004 else 0.004
            points[n] = TrajectoryPoint(mid1_x, mid1_y, t_curr, "correction")
            c_step = rem_dt * (0.9 + 0.2 * rf())
            t_curr += c_step if c_step > 0.004 else 0.004
            points[n + 1] = TrajectoryPoint(mid2_x, mid2_y, t_curr, "correction")
            c_step = rem_dt * (0.9 + 0.2 * rf())
            t_curr += c_step if c_step > 0.004 else 0.004
            points[n + 2] = TrajectoryPoint(x1, y1, t_curr, "correction")

        return points
