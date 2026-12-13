"""Locked 5-Gate Verification Suite for TAB 29: Newtonian Inertial Wheel Scroll Kinematics."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.kinematics.wheel_scroll import NewtonianScrollEngine, compute_scroll_speed_variance


def test_gate_a_functional_happy_path() -> None:
    engine = NewtonianScrollEngine(seed=42)
    burst = engine.generate_wheel_burst(delta_y=500.0, steps=16)
    assert len(burst) == 16
    total_dy = sum(e["delta_y"] for e in burst)
    assert abs(total_dy - 500.0) < 0.05
    assert compute_scroll_speed_variance(burst) > 1000.0


def test_gate_b_edge_case_and_adversarial() -> None:
    with pytest.raises(ValueError, match="friction_lambda"):
        NewtonianScrollEngine(friction_lambda=0.0)
    assert compute_scroll_speed_variance([]) == 0.0
    assert compute_scroll_speed_variance([{"speed": 100.0}]) == 0.0
    engine = NewtonianScrollEngine(seed=15)
    up_burst = engine.generate_wheel_burst(delta_y=-300.0, steps=10)
    assert abs(sum(e["delta_y"] for e in up_burst) + 300.0) < 0.05


def test_gate_c_sota_mathematical_invariant() -> None:
    engine = NewtonianScrollEngine(seed=88)
    session = engine.generate_reading_scroll_session(total_delta_y=1400.0)
    assert len(session) >= 24
    assert abs(sum(e["delta_y"] for e in session) - 1400.0) < 0.1
    max_gap = max(session[i]["t_ms"] - session[i - 1]["t_ms"] for i in range(1, len(session)))
    assert max_gap >= 180.0


def test_gate_d_latency_and_memory_leak_guard() -> None:
    engine = NewtonianScrollEngine(seed=33)
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(400):
        engine.generate_wheel_burst(delta_y=400.0, steps=15)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

