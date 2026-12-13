"""Locked 5-Gate Verification Suite for TAB 39: Thompson & UCB1 Bandit Proxy Rotator."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.transport.bandit_proxy_rotator import BanditProxyRotator


def test_gate_a_functional_happy_path() -> None:
    rot = BanditProxyRotator(["http://fast:8000", "http://slow:8000"], seed=42)
    for _ in range(10):
        rot.record_outcome("http://fast:8000", 200, rtt_ms=45.0, now=10.0)
        rot.record_outcome("http://slow:8000", 500, rtt_ms=1200.0, now=10.0)
    assert rot.select_proxy(policy="ucb1", now=20.0).proxy_url == "http://fast:8000"
    assert rot.select_proxy(policy="thompson", now=20.0).proxy_url == "http://fast:8000"


def test_gate_b_edge_case_and_adversarial() -> None:
    with pytest.raises(ValueError, match="at least one proxy"):
        BanditProxyRotator([])
    rot = BanditProxyRotator(["http://p1:80", "http://p2:80"], base_cooldown_sec=20.0, seed=7)
    rot.record_outcome("http://p1:80", 429, rtt_ms=300.0, now=100.0)
    rot.record_outcome("http://p2:80", 403, rtt_ms=300.0, now=105.0)
    chosen = rot.select_proxy(now=110.0)
    assert chosen.proxy_url == "http://p1:80"


def test_gate_c_sota_mathematical_invariant() -> None:
    rot = BanditProxyRotator(["http://p1:80"], base_cooldown_sec=10.0, max_cooldown_sec=100.0)
    a1 = rot.record_outcome("http://p1:80", 429, rtt_ms=200.0, now=0.0)
    assert a1.cooldown_until == 10.0
    a2 = rot.record_outcome("http://p1:80", 429, rtt_ms=200.0, now=10.0)
    assert a2.cooldown_until == 30.0
    a3 = rot.record_outcome("http://p1:80", 200, rtt_ms=80.0, now=35.0)
    assert a3.consecutive_failures == 0 and a3.cooldown_until == 0.0


def test_gate_d_latency_and_memory_leak_guard() -> None:
    rot = BanditProxyRotator([f"http://proxy{i}:8080" for i in range(10)], seed=42)
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(500):
        arm = rot.select_proxy(policy="thompson" if i % 2 else "ucb1", now=float(i))
        rot.record_outcome(arm.proxy_url, 200, rtt_ms=65.0, now=float(i))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

