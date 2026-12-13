"""Locked 5-Gate Verification Suite for TAB 33: KS & Wasserstein Biometric Validator."""
from pathlib import Path
import random
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.kinematics.biometric_validator import BiometricDistributionValidator


def test_gate_a_functional_happy_path() -> None:
    validator = BiometricDistributionValidator(random_seed=42)
    rng = random.Random(101)
    human_like = [rng.gauss(103.0, 12.5) for _ in range(90)]
    res = validator.evaluate_distribution_alignment(human_like)
    assert res["is_human_indistinguishable"] is True
    assert res["decision"] == "HUMAN_LIKE"
    assert res["p_value"] >= 0.05


def test_gate_b_edge_case_and_adversarial() -> None:
    validator = BiometricDistributionValidator(random_seed=42)
    constant_bot = [50.0] * 40
    res_bot = validator.evaluate_distribution_alignment(constant_bot)
    assert res_bot["is_human_indistinguishable"] is False
    assert res_bot["decision"] == "ANOMALOUS"
    assert validator.evaluate_distribution_alignment([])["decision"] == "INSUFFICIENT_DATA"


def test_gate_c_sota_mathematical_invariant() -> None:
    validator = BiometricDistributionValidator(random_seed=42)
    shifted = [x + 85.0 for x in validator.baseline_samples[:80]]
    res_shifted = validator.evaluate_distribution_alignment(shifted)
    assert res_shifted["is_human_indistinguishable"] is False
    assert res_shifted["wasserstein_distance"] > 70.0


def test_gate_d_latency_and_memory_leak_guard() -> None:
    validator = BiometricDistributionValidator(random_seed=42)
    sample = validator.baseline_samples[:60]
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(150):
        validator.evaluate_distribution_alignment(sample)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 300.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

