"""Locked 5-Gate Verification Suite for TAB 36: RFC 9110 ETag 304 Conditional Delta Cache."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.transport.etag_cache import ETagConditionalCache


def test_gate_a_functional_happy_path() -> None:
    cache = ETagConditionalCache(":memory:")
    r1 = cache.process_response("https://api.store.com/item/", 200, "v1 body", {"price": 99}, etag='W/"123"', last_modified="Wed, 21 Oct 2026 07:28:00 GMT")
    assert r1.status == "ADDED"
    hdrs = cache.get_conditional_headers("https://api.store.com/item")
    assert hdrs["If-None-Match"] == 'W/"123"'
    assert hdrs["If-Modified-Since"] == "Wed, 21 Oct 2026 07:28:00 GMT"
    r2 = cache.process_response("https://api.store.com/item", 304)
    assert r2.status == "UNCHANGED"
    assert r2.from_304_cache is True
    assert r2.body == "v1 body"
    assert r2.structured_data == {"price": 99}
    cache.close()


def test_gate_b_edge_case_and_adversarial(tmp_path: Path) -> None:
    db_file = tmp_path / "delta_etag.sqlite"
    cache = ETagConditionalCache(db_file)
    assert cache.get_conditional_headers("https://unknown.org") == {}
    cache.process_response("https://unknown.org", 200, "line1\nline2", {"stock": True}, etag='"e1"')
    r_mod = cache.process_response("https://unknown.org", 200, "line1\nline3", {"stock": False}, etag='"e2"')
    assert r_mod.status == "MODIFIED"
    assert r_mod.changed_fields == {"stock": {"old": True, "new": False}}
    assert "-line2" in r_mod.line_diff and "+line3" in r_mod.line_diff
    cache.close()


def test_gate_c_sota_mathematical_invariant() -> None:
    cache = ETagConditionalCache(":memory:")
    cache.process_response("https://EXAMPLE.com/ Path/ ", 200, "same", {"a": 1}, etag='"tag1"')
    r_same = cache.process_response("https://example.com/ Path", 200, "same", {"a": 1}, etag='"tag1"')
    assert r_same.status == "UNCHANGED"
    assert r_same.changed_fields == {}
    cache.close()


def test_gate_d_latency_and_memory_leak_guard() -> None:
    cache = ETagConditionalCache(":memory:")
    cache.process_response("https://bench.org/item", 200, "payload", {"v": 1}, etag='"v1"')
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(300):
        cache.get_conditional_headers("https://bench.org/item")
        cache.process_response("https://bench.org/item", 304)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    cache.close()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

