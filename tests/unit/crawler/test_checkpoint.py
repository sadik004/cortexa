"""Locked 5-Gate Verification Suite for TAB 65: Crash-Resilient WAL Checkpoint & Frontier Store."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.crawler.checkpoint import CrashResilientCheckpointStore


def test_gate_a_functional_happy_path() -> None:
    store = CrashResilientCheckpointStore(":memory:")
    assert store.enqueue_if_new("job1", "https://a.io/low", depth=1, priority_score=1.2) is True
    assert store.enqueue_if_new("job1", "https://a.io/high", depth=1, priority_score=5.5) is True
    pending = store.get_pending_frontier("job1")
    assert [p["url"] for p in pending] == ["https://a.io/high", "https://a.io/low"]
    store.close()


def test_gate_b_edge_case_and_adversarial() -> None:
    store = CrashResilientCheckpointStore(":memory:")
    store.enqueue_if_new("job1", "https://a.io/done", depth=0, priority_score=3.0)
    store.mark_completed("job1", "https://a.io/done", status_code=200)
    assert store.enqueue_if_new("job1", "https://a.io/done?utm_source=x", depth=1, priority_score=9.0) is False
    assert store.get_pending_frontier("job1") == []
    assert store.get_completed_urls("job1") == ["https://a.io/done"]
    store.close()


def test_gate_c_sota_mathematical_invariant() -> None:
    store = CrashResilientCheckpointStore(":memory:")
    for i, prio in enumerate([2.1, 8.4, 4.0, 6.2]):
        store.enqueue_if_new("job2", f"https://a.io/{i}", depth=1, priority_score=prio)
    scores = [r["priority_score"] for r in store.get_pending_frontier("job2")]
    assert scores == sorted(scores, reverse=True)
    store.close()


def test_gate_d_latency_and_memory_leak_guard() -> None:
    store = CrashResilientCheckpointStore(":memory:")
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(250):
        store.enqueue_if_new("perf", f"https://a.io/p/{i}", depth=1, priority_score=float(i))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    store.close()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

