"""Locked 5-Gate Verification Suite for TAB 64: SQLite WAL Incremental Delta & Change Store."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.crawler.delta_store import DeltaCrawlStore


def test_gate_a_functional_happy_path() -> None:
    store = DeltaCrawlStore(":memory:")
    r1 = store.evaluate_and_upsert("https://shop.io/p/1", "# GPU\nPrice: $1999", {"price": 1999}, etag='"v1"')
    assert r1.status == "ADDED"
    assert store.get_conditional_headers("https://shop.io/p/1") == {"If-None-Match": '"v1"'}

    r2 = store.evaluate_and_upsert("https://shop.io/p/1", "# GPU\nPrice: $1999", {"price": 1999}, etag='"v1"')
    assert r2.status == "UNCHANGED"


def test_gate_b_edge_case_and_adversarial() -> None:
    store = DeltaCrawlStore(":memory:")
    store.evaluate_and_upsert("https://shop.io/p/1", "Initial text", {"stock": True}, etag='"v1"')
    r_304 = store.evaluate_and_upsert("https://shop.io/p/1", "", None, http_status=304)
    assert r_304.status == "UNCHANGED"


def test_gate_c_sota_mathematical_invariant() -> None:
    store = DeltaCrawlStore(":memory:")
    store.evaluate_and_upsert("https://shop.io/p/1", "# GPU\nPrice: $1999", {"price": 1999})
    r_mod = store.evaluate_and_upsert("https://shop.io/p/1", "# GPU\nPrice: $1799", {"price": 1799})
    assert r_mod.status == "MODIFIED"
    assert r_mod.changed_fields == {"price": {"old": 1999, "new": 1799}}
    assert "-Price: $1999" in r_mod.line_diff and "+Price: $1799" in r_mod.line_diff
    store.close()


def test_gate_d_latency_and_memory_leak_guard() -> None:
    store = DeltaCrawlStore(":memory:")
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(200):
        store.evaluate_and_upsert(f"https://shop.io/item/{i}", f"Product {i}", {"id": i})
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

