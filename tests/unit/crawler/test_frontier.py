"""Locked 5-Gate Verification Suite for TAB 60: Craw4LLM Priority Frontier & AIMD Host Politeness."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.crawler.frontier import HostPolitenessController, PriorityCrawlFrontier


def test_gate_a_functional_happy_path() -> None:
    frontier = PriorityCrawlFrontier(target_query="h100 pricing", max_depth=3)
    assert frontier.push("https://cloud.io/about", anchor_text="About Us", depth=1) is True
    assert frontier.push("https://cloud.io/pricing/h100", anchor_text="H100 GPU Pricing", depth=1, parent_score=2.0) is True
    first = frontier.pop()
    assert first is not None
    assert first.url == "https://cloud.io/pricing/h100"
    assert first.priority_score > 5.0


def test_gate_b_edge_case_and_adversarial() -> None:
    frontier = PriorityCrawlFrontier(max_depth=2)
    assert frontier.push("https://cloud.io/login", depth=1) is False
    assert frontier.push("https://cloud.io/checkout?replytocom=5", depth=1) is False
    assert frontier.push("https://cloud.io/deep", depth=3) is False
    assert frontier.pop() is None


def test_gate_c_sota_mathematical_invariant() -> None:
    ctrl = HostPolitenessController(min_delay_ms=50.0, max_delay_ms=10000.0)
    st_ok = ctrl.record_observation("https://api.io/v1", 200, 80.0)
    d_before = st_ok.current_delay_ms
    st_throttled = ctrl.record_observation("https://api.io/v1", 429, 200.0, retry_after_header="2")
    assert st_throttled.current_delay_ms >= max(d_before * 2.0, 2000.0)
    assert st_throttled.concurrency_limit < 4


def test_gate_d_latency_and_memory_leak_guard() -> None:
    frontier = PriorityCrawlFrontier(target_query="enterprise api")
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(400):
        frontier.push(f"https://docs.io/api/v{i}", anchor_text="Enterprise API", depth=1)
    while len(frontier) > 0:
        frontier.pop()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

