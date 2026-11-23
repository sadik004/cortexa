from __future__ import annotations

import math

from dataclasses import dataclass
import random
from typing import List, Sequence


@dataclass(frozen=True)
class SliderDragStep:
    offset_x: float
    offset_y: float
    timestamp_ms: float


@dataclass(frozen=True)
class SliderPuzzleSolution:
    gap_x: int
    confidence: float
    trajectory: List[SliderDragStep]


class LocalSliderPuzzleSolver:
    """Detects slider alignment notch coordinates via column edge energy and synthesizes human minimum-jerk drag trajectories."""

    def __init__(self, seed: int = 42) -> None:
        self._rng = random.Random(seed)

    @staticmethod
    def detect_gap_column(
        grayscale_grid: Sequence[Sequence[int]], min_search_x: int = 40
    ) -> tuple[int, float]:
        if not grayscale_grid or not grayscale_grid[0]:
            raise ValueError("Empty grayscale image grid")
        height = len(grayscale_grid)
        width = len(grayscale_grid[0])
        start_x = max(1, min(int(min_search_x), width - 1))

        best_x = start_x
        best_energy = -1.0
        total_energy = 0.0

        for x in range(start_x, width):
            col_energy = 0.0
            for y in range(height):
                col_energy += abs(int(grayscale_grid[y][x]) - int(grayscale_grid[y][x - 1]))
            total_energy += col_energy
            if col_energy > best_energy:
                best_energy = col_energy
                best_x = x

        avg_energy = total_energy / max(1, width - start_x)
        conf = round(min(1.0, best_energy / max(1.0, avg_energy * 2.5)), 4)
        return best_x, conf

    def build_drag_trajectory(
        self, gap_x: int, steps: int = 24, duration_ms: float = 540.0
    ) -> List[SliderDragStep]:
        n = max(6, int(steps))
        overshoot = self._rng.uniform(2.0, 4.5)
        target_peak = float(gap_x) + overshoot
        points: List[SliderDragStep] = []

        main_steps = n - 3
        oy_state = 0.0
        for i in range(main_steps):
            tau = i / float(max(1, main_steps - 1))
            poly = (10.0 * (tau**3)) - (15.0 * (tau**4)) + (6.0 * (tau**5))
            cur_x = round(target_peak * poly, 2)
            oy_state = (0.78 * oy_state) + self._rng.gauss(0.0, 0.35)
            cur_y = round(oy_state * math.sin(math.pi * tau * 0.85), 2)
            t_ms = round(duration_ms * 0.85 * tau, 2)
            points.append(SliderDragStep(offset_x=cur_x, offset_y=cur_y, timestamp_ms=t_ms))

        base_t = points[-1].timestamp_ms
        for j, frac in enumerate((0.6, 0.2, 0.0), start=1):
            corr_x = round(float(gap_x) + overshoot * frac, 2)
            oy_state = (0.78 * oy_state) + self._rng.gauss(0.0, 0.18)
            points.append(
                SliderDragStep(
                    offset_x=corr_x,
                    offset_y=round(oy_state * (1.0 - (j / 3.0)), 2),
                    timestamp_ms=round(base_t + j * 28.0, 2),
                )
            )
        return points

    def solve_puzzle(
        self, grayscale_grid: Sequence[Sequence[int]], min_search_x: int = 40
    ) -> SliderPuzzleSolution:
        gap_x, conf = self.detect_gap_column(grayscale_grid, min_search_x=min_search_x)
        traj = self.build_drag_trajectory(gap_x)
        return SliderPuzzleSolution(gap_x=gap_x, confidence=conf, trajectory=traj)
