"""Locked 5-Gate Verification Suite for TAB 26: Minimum-Jerk & Fitts's Law Overshoot Trajectory."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.kinematics.mouse_trajectory import MinimumJerkFittsPlanner


def test_gate_a_functional_happy_path() -> None:
    planner = MinimumJerkFittsPlanner(seed=42)
    pts = planner.generate_trajectory((50.0, 80.0), (550.0, 420.0), target_width_px=28.0, steps=24)
    assert len(pts) == 27
    assert (pts[0].x, pts[0].y) == (50.0, 80.0)
    assert (pts[-1].x, pts[-1].y) == (550.0, 420.0)
    assert pts[-1].phase == "correction"
    for i in range(1, len(pts)):
        assert pts[i].t_sec > pts[i - 1].t_sec


def test_gate_b_edge_case_and_adversarial() -> None:
    planner = MinimumJerkFittsPlanner(seed=7)
    short_pts = planner.generate_trajectory((10.0, 10.0), (15.0, 12.0), steps=8)
    assert len(short_pts) == 8
    assert (short_pts[-1].x, short_pts[-1].y) == (15.0, 12.0)
    zero_pts = planner.generate_trajectory((20.0, 20.0), (20.0, 20.0), steps=5)
    assert all((p.x, p.y) == (20.0, 20.0) for p in zero_pts)


def test_gate_c_sota_mathematical_invariant() -> None:
    planner = MinimumJerkFittsPlanner()
    assert planner.minimum_jerk_progress(0.0) == 0.0
    assert abs(planner.minimum_jerk_progress(0.5) - 0.5) < 1e-9
    assert planner.minimum_jerk_progress(1.0) == 1.0
    mt_easy = planner.compute_fitts_duration(distance_px=120.0, target_width_px=80.0)
    mt_hard = planner.compute_fitts_duration(distance_px=900.0, target_width_px=12.0)
    assert 0.16 <= mt_easy < mt_hard <= 1.85


def test_gate_d_latency_and_memory_leak_guard() -> None:
    planner = MinimumJerkFittsPlanner(seed=99)
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(400):
        planner.generate_trajectory((0.0, 0.0), (800.0, 600.0), steps=30)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 1000.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

