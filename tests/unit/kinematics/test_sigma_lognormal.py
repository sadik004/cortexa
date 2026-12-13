"""Locked 5-Gate Verification Suite for TAB 25: Sigma-Lognormal Motor Velocity Engine."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.kinematics.sigma_lognormal import LognormalStrokeSpec, SigmaLognormalMotor


def test_gate_a_functional_happy_path() -> None:
    motor = SigmaLognormalMotor(mu=-0.80, sigma=0.45, t0=0.04)
    profile = motor.generate_cumulative_profile(steps=25, duration_s=0.45)
    assert len(profile) == 25
    assert profile[0] == 0.0
    assert profile[-1] == 1.0
    for i in range(1, len(profile)):
        assert profile[i] >= profile[i - 1]


def test_gate_b_edge_case_and_adversarial() -> None:
    with pytest.raises(ValueError, match="sigma"):
        SigmaLognormalMotor(sigma=0.0)
    motor = SigmaLognormalMotor(mu=-0.80, sigma=0.45, t0=0.05)
    assert motor.compute_velocity(0.01) == 0.0
    assert motor.compute_velocity(0.05) == 0.0
    strokes = [
        LognormalStrokeSpec(amplitude=1.0, t0=0.04, mu=-0.85, sigma=0.40),
        LognormalStrokeSpec(amplitude=0.25, t0=0.18, mu=-0.95, sigma=0.35),
    ]
    multi_prof = motor.generate_cumulative_profile(steps=20, duration_s=0.50, strokes=strokes)
    assert multi_prof[0] == 0.0 and multi_prof[-1] == 1.0


def test_gate_c_sota_mathematical_invariant() -> None:
    motor = SigmaLognormalMotor(mu=-0.80, sigma=0.45, t0=0.04)
    # Mode for mu=-0.80, sigma=0.45 is exp(-0.80 - 0.45^2)=0.367s; full stroke horizon is 1.0s
    metrics = motor.analyze_kinematic_asymmetry(steps=50, duration_s=1.0)
    assert metrics["peak_velocity"] > 1.5
    assert 0.08 <= metrics["peak_time_ratio"] < 0.45
    assert metrics["is_right_skewed"] == 1.0


def test_gate_d_latency_and_memory_leak_guard() -> None:
    motor = SigmaLognormalMotor()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        motor.generate_cumulative_profile(steps=35, duration_s=0.40)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

