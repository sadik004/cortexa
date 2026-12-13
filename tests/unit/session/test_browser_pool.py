"""Locked 5-Gate Verification Suite for TAB 43: Browser Context Pool & Flag Sanitizer."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.session.browser_pool import StealthBrowserContextPool


def test_gate_a_functional_happy_path() -> None:
    pool = StealthBrowserContextPool(max_contexts=2, max_pages_per_context=2)
    c1 = pool.acquire_context("win11", "http://p1:8080")
    assert c1.context_id == "ctx_1" and c1.pages_served == 1
    pool.release_context(c1.context_id)
    c2 = pool.acquire_context("win11", "http://p1:8080")
    assert c2.context_id == "ctx_1" and c2.pages_served == 2
    pool.release_context(c2.context_id)
    c3 = pool.acquire_context("win11", "http://p1:8080")
    assert c3.context_id == "ctx_2" and c3.pages_served == 1


def test_gate_b_edge_case_and_adversarial() -> None:
    with pytest.raises(ValueError, match="max_contexts"):
        StealthBrowserContextPool(max_contexts=0)
    pool = StealthBrowserContextPool(max_contexts=1, max_pages_per_context=10)
    c1 = pool.acquire_context("p1", "direct")
    with pytest.raises(RuntimeError, match="exhausted"):
        pool.acquire_context("p2", "direct")
    pool.release_context(c1.context_id, tainted=True)
    c2 = pool.acquire_context("p1", "direct")
    assert c2.context_id != c1.context_id


def test_gate_c_sota_mathematical_invariant() -> None:
    pool = StealthBrowserContextPool()
    args = pool.build_sanitized_launch_args(["--enable-automation", "--window-size=1920,1080"])
    assert "--enable-automation" not in args
    assert "--disable-blink-features=AutomationControlled" in args
    assert "--window-size=1920,1080" in args


def test_gate_d_latency_and_memory_leak_guard() -> None:
    pool = StealthBrowserContextPool(max_contexts=4, max_pages_per_context=5)
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(400):
        ctx = pool.acquire_context(f"p_{i % 3}", "direct")
        pool.release_context(ctx.context_id)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

