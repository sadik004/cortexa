"""Locked 5-Gate Verification Suite for TAB 70: Redis ZSET Frontier & Streams Bus."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.infra.redis_bus import RedisDistributedFrontierAndStreamBus


def test_gate_a_functional_happy_path() -> None:
    bus = RedisDistributedFrontierAndStreamBus("redis://memory/test_a")
    assert bus.push_frontier_url("f1", "https://a.io/low", 1.5) is True
    assert bus.push_frontier_url("f1", "https://a.io/high", 9.2) is True
    popped = bus.pop_frontier_urls("f1", count=1)
    assert popped == [("https://a.io/high", 9.2)]
    assert bus.frontier_size("f1") == 1


def test_gate_b_edge_case_and_adversarial() -> None:
    bus = RedisDistributedFrontierAndStreamBus("redis://memory/test_b")
    assert bus.push_frontier_url("f2", "https://a.io/dup", 3.0) is True
    assert bus.push_frontier_url("f2", "https://a.io/dup", 9.9) is False
    assert bus.push_frontier_url("f2", "   ", 5.0) is False


def test_gate_c_sota_mathematical_invariant() -> None:
    bus = RedisDistributedFrontierAndStreamBus("redis://memory/test_c")
    for i in range(15):
        bus.xadd_event("s1", {"seq": i}, maxlen=5)
    events = bus.xread_events("s1", count=20)
    assert len(events) == 5
    assert [int(e[1]["seq"]) for e in events] == [10, 11, 12, 13, 14]


def test_gate_d_latency_and_memory_leak_guard() -> None:
    bus = RedisDistributedFrontierAndStreamBus("redis://memory/test_d")
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(400):
        bus.push_frontier_url("perf_f", f"https://a.io/{i}", float(i))
    bus.pop_frontier_urls("perf_f", count=400)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

