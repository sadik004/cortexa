"""Locked 5-Gate Verification Suite for TAB 101: Local Visual Gap Edge-Detection & Minimum-Jerk Solver."""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.runtime.puzzle_solver import (
    LocalSliderPuzzleSolver,
    SliderDragStep,
    SliderPuzzleSolution,
)


def test_local_slider_puzzle_gap_detection_and_minimum_jerk_drag() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 11 specification document."""
    width, height = 200, 60
    grid = [[40 for _ in range(width)] for _ in range(height)]
    for y in range(10, 50):
        for x in range(135, 165):
            grid[y][x] = 220

    solver = LocalSliderPuzzleSolver(seed=99)
    sol = solver.solve_puzzle(grid, min_search_x=45)
    assert sol.gap_x == 135
    assert sol.confidence > 0.8
    assert sol.trajectory[-1].offset_x == 135.0
    max_x = max(p.offset_x for p in sol.trajectory)
    assert max_x > 135.0


def test_gate_a_notch_column_gradient_energy_invariants() -> None:
    # Construct a synthetic grayscale image with background noise and a vertical edge step at x=88
    width, height = 150, 40
    grid = [[50 for _ in range(width)] for _ in range(height)]
    for y in range(height):
        for x in range(88, 120):
            grid[y][x] = 180

    solver = LocalSliderPuzzleSolver()
    gap_x, conf = solver.detect_gap_column(grid, min_search_x=30)
    assert gap_x == 88
    assert 0.0 <= conf <= 1.0
    assert conf > 0.5


def test_gate_b_flash_hogan_minimum_jerk_and_overshoot_invariants() -> None:
    solver = LocalSliderPuzzleSolver(seed=42)
    traj = solver.build_drag_trajectory(gap_x=120, steps=24, duration_ms=600.0)
    assert len(traj) == 24

    # Timestamp monotonicity
    for i in range(len(traj) - 1):
        assert traj[i].timestamp_ms < traj[i + 1].timestamp_ms

    # Final position must land exactly at gap_x
    assert traj[-1].offset_x == 120.0

    # Human overshoot invariant: peak position must exceed gap_x
    peak_x = max(p.offset_x for p in traj)
    assert peak_x > 120.0
    assert peak_x <= 120.0 + 5.0

    # Micro-tremor on Y axis: bounded within normal human mouse tremor (|y| <= 3.0px)
    for p in traj:
        assert abs(p.offset_y) <= 3.0


def test_gate_c_boundary_conditions_and_empty_grid_rejection() -> None:
    solver = LocalSliderPuzzleSolver()
    with pytest.raises(ValueError, match="Empty grayscale image grid"):
        solver.detect_gap_column([])

    with pytest.raises(ValueError, match="Empty grayscale image grid"):
        solver.detect_gap_column([[]])

    # Min search x clamped safely to width - 1
    grid = [[10, 20, 30], [10, 20, 30]]
    gx, cf = solver.detect_gap_column(grid, min_search_x=999)
    assert gx == 2


def test_gate_d_latency_and_memory_leak_guard() -> None:
    width, height = 100, 30
    grid = [[10 for _ in range(width)] for _ in range(height)]
    for y in range(height):
        for x in range(60, 80):
            grid[y][x] = 200

    solver = LocalSliderPuzzleSolver(seed=1337)
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(200):
        _ = solver.solve_puzzle(grid, min_search_x=20)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
