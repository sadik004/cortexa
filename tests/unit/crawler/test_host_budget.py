"""Locked 5-Gate Verification Suite for TAB 61: Host-Aware ICC1 & Sample-Then-Deepen Allocator."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.crawler.host_budget import (
    SampleThenDeepenAllocator,
    compute_shrout_fleiss_icc1,
    spearman_brown_reliability,
)


def test_gate_a_functional_happy_path() -> None:
    alloc = SampleThenDeepenAllocator(probe_sample_size=3, min_host_pages=3, max_host_pages=100)
    for s in (0.9, 0.85, 0.95):
        st_good = alloc.record_page_quality("https://highyield.org/p", s)
    assert st_good.phase == "DEEPENING"
    assert st_good.allocated_max_depth_pages >= 70
    assert alloc.can_fetch_more("https://highyield.org") is True

    for s in (0.1, 0.2, 0.1):
        st_bad = alloc.record_page_quality("https://spamfarm.biz/p", s)
    assert st_bad.phase == "CAPPED"
    assert alloc.can_fetch_more("https://spamfarm.biz") is False


def test_gate_b_edge_case_and_adversarial() -> None:
    assert compute_shrout_fleiss_icc1({}) == 0.0
    assert compute_shrout_fleiss_icc1({"only_one_host": [0.9, 0.8]}) == 0.0
    assert spearman_brown_reliability(0.0, 0.5) == 0.0


def test_gate_c_sota_mathematical_invariant() -> None:
    icc = compute_shrout_fleiss_icc1(
        {
            "host_a": [0.95, 0.92, 0.94],
            "host_b": [0.10, 0.12, 0.08],
            "host_c": [0.50, 0.52, 0.48],
        }
    )
    assert 0.90 <= icc <= 1.0
    rel = spearman_brown_reliability(3.0, icc)
    assert rel > icc


def test_gate_d_latency_and_memory_leak_guard() -> None:
    alloc = SampleThenDeepenAllocator()
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(300):
        alloc.record_page_quality(f"host_{i % 20}.org", 0.8 if (i % 2 == 0) else 0.2)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

