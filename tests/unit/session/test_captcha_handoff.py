"""Locked 5-Gate Verification Suite for TAB 47: Challenge Loop Circuit Breaker & Human Handoff."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.session.captcha_handoff import CaptchaLoopAndHandoffManager


def test_gate_a_functional_happy_path() -> None:
    mgr = CaptchaLoopAndHandoffManager(max_challenges=3)
    r1 = mgr.record_navigation("https://site.io/1", is_challenge=True)
    assert r1["recommended_action"] == "ROTATE_IDENTITY" and r1["circuit_state"] == "HALF_OPEN"
    r2 = mgr.record_navigation("https://site.io/1", is_challenge=True)
    assert r2["recommended_action"] == "ROTATE_IDENTITY"
    r3 = mgr.record_navigation("https://site.io/1", is_challenge=True)
    assert r3["recommended_action"] == "ABORT_AND_HANDOFF"
    assert r3["circuit_state"] == "OPEN"
    assert r3["handoff_ticket"]["handoff_status"] == "PENDING_HUMAN_OPERATOR"


def test_gate_b_edge_case_and_adversarial() -> None:
    with pytest.raises(ValueError, match="max_challenges"):
        CaptchaLoopAndHandoffManager(max_challenges=0)
    mgr = CaptchaLoopAndHandoffManager(max_challenges=2)
    mgr.record_navigation("https://site.io", is_challenge=True)
    ok = mgr.record_navigation("https://site.io", is_challenge=False)
    assert ok["recommended_action"] == "PROCEED" and ok["circuit_state"] == "CLOSED"


def test_gate_c_sota_mathematical_invariant() -> None:
    mgr = CaptchaLoopAndHandoffManager(max_challenges=3)
    for _ in range(5):
        rep = mgr.record_navigation("https://site.io", is_challenge=True)
    assert 0.0 <= rep["trust_score"] <= 1.0
    assert rep["trust_score"] == 0.0


def test_gate_d_latency_and_memory_leak_guard() -> None:
    mgr = CaptchaLoopAndHandoffManager(max_challenges=3)
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(500):
        mgr.record_navigation("https://site.io", is_challenge=(i % 4 == 0))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 150.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

