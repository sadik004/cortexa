"""Locked 5-Gate Verification Suite for TAB 27: Ornstein-Uhlenbeck 8-12 Hz Physiological Tremor."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.kinematics.mouse_trajectory import MinimumJerkFittsPlanner
from cortexa.kinematics.physiological_tremor import PhysiologicalTremorEngine


def test_gate_a_functional_happy_path() -> None:
    planner = MinimumJerkFittsPlanner(seed=42)
    base_pts = planner.generate_trajectory((100.0, 100.0), (450.0, 320.0), steps=20)
    tremor = PhysiologicalTremorEngine(tremor_hz=10.0, seed=42)
    mod_pts = tremor.apply_to_trajectory(base_pts)
    assert len(mod_pts) == len(base_pts)
    assert (mod_pts[0].x, mod_pts[0].y) == (100.0, 100.0)
    assert (mod_pts[-1].x, mod_pts[-1].y) == (450.0, 320.0)
    assert any((m.x, m.y) != (b.x, b.y) for m, b in zip(mod_pts[1:-1], base_pts[1:-1]))


def test_gate_b_edge_case_and_adversarial() -> None:
    with pytest.raises(ValueError, match="8.0-12.0 Hz"):
        PhysiologicalTremorEngine(tremor_hz=3.5)
    with pytest.raises(ValueError, match="8.0-12.0 Hz"):
        PhysiologicalTremorEngine(tremor_hz=25.0)
    tremor = PhysiologicalTremorEngine(seed=11)
    assert tremor.generate_tremor_offsets([]) == []
    assert tremor.generate_tremor_offsets([0.0]) == [(0.0, 0.0)]


def test_gate_c_sota_mathematical_invariant() -> None:
    tremor = PhysiologicalTremorEngine(tremor_hz=9.5, seed=101)
    offsets = tremor.generate_tremor_offsets([i * 0.015 for i in range(40)])
    assert offsets[0] == (0.0, 0.0)
    assert offsets[-1] == (0.0, 0.0)
    magnitudes = [abs(dx) + abs(dy) for dx, dy in offsets[1:-1]]
    assert 0.05 < (sum(magnitudes) / len(magnitudes)) < 5.0


def test_gate_d_latency_and_memory_leak_guard() -> None:
    tremor = PhysiologicalTremorEngine(seed=55)
    ts = [i * 0.012 for i in range(40)]
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        tremor.generate_tremor_offsets(ts)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 1000.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

