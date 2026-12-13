"""Locked 5-Gate Verification Suite for TAB 63: Universal Pagination & Cursor Engine."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.crawler.pagination import UniversalPaginationEngine


def test_gate_a_functional_happy_path() -> None:
    eng = UniversalPaginationEngine()
    p_rel = eng.detect("https://shop.io/catalog", '<link rel="next" href="/catalog?page=2">')
    assert p_rel.strategy == "URL_NEXT" and p_rel.next_url == "https://shop.io/catalog?page=2"

    p_cur = eng.detect("https://api.shop.io/gql", '{"data":{"items":{"pageInfo":{"hasNextPage":true,"endCursor":"c_99"}}}}')
    assert p_cur.strategy == "CURSOR_API" and p_cur.next_cursor == "c_99"


def test_gate_b_edge_case_and_adversarial() -> None:
    eng = UniversalPaginationEngine()
    p_btn = eng.detect("https://shop.io/list", '<button id="load-more-btn">Load More</button>')
    assert p_btn.strategy == "LOAD_MORE_BUTTON" and p_btn.button_selector == "button#load-more-btn"

    p_inf = eng.detect("https://shop.io/feed", '<div data-infinite-scroll="true"></div>')
    assert p_inf.strategy == "INFINITE_SCROLL"
    assert eng.detect("https://shop.io/end", "<p>No more items</p>").strategy == "NONE"


def test_gate_c_sota_mathematical_invariant() -> None:
    eng = UniversalPaginationEngine()
    p_inc = eng.detect("https://shop.io/items?page=3", '<a href="/items?page=4">4</a>')
    assert p_inc.strategy == "URL_NEXT"
    assert p_inc.next_url == "https://shop.io/items?page=4"


def test_gate_d_latency_and_memory_leak_guard() -> None:
    eng = UniversalPaginationEngine()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(300):
        eng.detect("https://shop.io/items?page=1", '<a href="/items?page=2">Next &raquo;</a>')
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

