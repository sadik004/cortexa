"""Locked 5-Gate Verification Suite for TAB 42: 4-Tier Smart Acquisition Cascade Router."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.transport.tier_router import FourTierAcquisitionRouter


def test_gate_a_functional_happy_path() -> None:
    router = FourTierAcquisitionRouter(failure_threshold=3, seed=42)
    handlers = {
        "TIER_1_HTTP": lambda u: {"status": 403, "body": ""},
        "TIER_2_JA4": lambda u: {"status": 200, "body": "JA4_SUCCESS"},
        "TIER_3_BROWSER": lambda u: {"status": 200, "body": "BROWSER_SUCCESS"},
    }
    r1 = router.execute_cascade("https://target.io/p1", handlers)
    assert r1["winning_tier"] == "TIER_2_JA4"
    assert r1["attempted_tiers"] == ["TIER_1_HTTP", "TIER_2_JA4"]

    r2 = router.execute_cascade("https://target.io/p2", handlers)
    assert r2["winning_tier"] == "TIER_2_JA4"
    assert r2["attempted_tiers"] == ["TIER_2_JA4"]


def test_gate_b_edge_case_and_adversarial() -> None:
    router = FourTierAcquisitionRouter(failure_threshold=2, recovery_timeout_sec=10.0)
    bad_handlers = {"TIER_1_HTTP": lambda u: {"status": 503, "body": ""}}
    with pytest.raises(RuntimeError, match="All acquisition tiers failed"):
        router.execute_cascade("https://dead.io/1", bad_handlers, now=1.0)
    with pytest.raises(RuntimeError, match="All acquisition tiers failed"):
        router.execute_cascade("https://dead.io/1", bad_handlers, now=2.0)
    assert router.get_circuit_state("https://dead.io/1", now=5.0) == "OPEN"
    with pytest.raises(RuntimeError, match="CircuitBreaker is OPEN"):
        router.execute_cascade("https://dead.io/1", bad_handlers, now=5.0)
    assert router.get_circuit_state("https://dead.io/1", now=15.0) == "HALF_OPEN"


def test_gate_c_sota_mathematical_invariant() -> None:
    router = FourTierAcquisitionRouter(base_delay_sec=0.1, max_delay_sec=1.0, seed=99)
    delays = [router.compute_full_jitter_delay(attempt=3) for _ in range(50)]
    assert all(0.0 <= d <= 0.4 for d in delays)
    assert len(set(delays)) > 30


def test_gate_d_latency_and_memory_leak_guard() -> None:
    router = FourTierAcquisitionRouter()
    handlers = {"TIER_1_HTTP": lambda u: {"status": 200, "body": "ok"}}
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(400):
        router.execute_cascade("https://fast.io/x", handlers)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

