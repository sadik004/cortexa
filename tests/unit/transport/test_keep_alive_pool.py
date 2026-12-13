"""Locked 5-Gate Verification Suite for TAB 35: HTTP Keep-Alive Connection Pool."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.transport.keep_alive_pool import KeepAliveConnectionPool


def test_gate_a_functional_happy_path() -> None:
    pool = KeepAliveConnectionPool(max_per_host=2, idle_ttl_sec=30.0)
    s1 = pool.acquire_slot("https://shop.example.com/items", now=100.0)
    assert s1.reuse_count == 0
    pool.release_slot(s1, now=101.0)
    s2 = pool.acquire_slot("https://shop.example.com/cart", now=105.0)
    assert s2.slot_id == s1.slot_id
    assert s2.reuse_count == 1
    assert pool.warm_reuses == 1


def test_gate_b_edge_case_and_adversarial() -> None:
    with pytest.raises(ValueError, match="max_per_host"):
        KeepAliveConnectionPool(max_per_host=0)
    pool = KeepAliveConnectionPool(max_per_host=1, idle_ttl_sec=10.0)
    s1 = pool.acquire_slot("https://a.com", now=0.0)
    with pytest.raises(RuntimeError, match="exhausted"):
        pool.acquire_slot("https://a.com", now=1.0)
    pool.release_slot(s1, now=2.0)
    s_expired = pool.acquire_slot("https://a.com", now=25.0)
    assert s_expired.slot_id != s1.slot_id


def test_gate_c_sota_mathematical_invariant() -> None:
    pool = KeepAliveConnectionPool()
    raw = {"accept": "*/*", "user-agent": "Mozilla/5.0", "sec-ch-ua": '"Chromium";v="124"', "x-custom": "1"}
    ordered = pool.order_headers_canonically(raw)
    keys = [k for k, _ in ordered]
    assert keys == ["sec-ch-ua", "User-Agent", "Accept", "x-custom"]


def test_gate_d_latency_and_memory_leak_guard() -> None:
    pool = KeepAliveConnectionPool(max_per_host=4, idle_ttl_sec=60.0)
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(500):
        slot = pool.acquire_slot("https://fast.example.org/p", now=float(i) * 0.1)
        pool.release_slot(slot, now=float(i) * 0.1 + 0.05)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 150.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

