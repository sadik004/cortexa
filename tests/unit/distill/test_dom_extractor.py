"""Locked 5-Gate Verification Suite for TAB 55: Hybrid DOM & Static HTML Record Extractor."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.distill.dom_extractor import HybridDOMRecordExtractor

CATALOG_HTML = """
<div class="grid">
  <div class="product-card">
    <div class="nested-wrapper">
      <a class="prod-link" href="/items/gpu-1">RTX 5090</a>
      <span class="price-tag">$1,999.00</span>
    </div>
  </div>
  <div class="product-card">
    <div class="nested-wrapper">
      <a class="prod-link" href="/items/gpu-2">RTX 5080</a>
      <span class="price-tag">$1,199.50</span>
    </div>
  </div>
</div>
"""


def test_gate_a_functional_happy_path() -> None:
    ext = HybridDOMRecordExtractor()
    recs = ext.extract_records(
        CATALOG_HTML,
        "div.product-card",
        {"name": "a.prod-link", "url": "a.prod-link@href", "price": "span.price-tag@price"},
        base_url="https://hardware.io",
    )
    assert len(recs) == 2
    assert recs[0] == {"name": "RTX 5090", "url": "https://hardware.io/items/gpu-1", "price": 1999.0}
    assert recs[1] == {"name": "RTX 5080", "url": "https://hardware.io/items/gpu-2", "price": 1199.5}


def test_gate_b_edge_case_and_adversarial() -> None:
    ext = HybridDOMRecordExtractor()
    assert ext.extract_records("", "div.card", {"a": "span"}) == []
    recs = ext.extract_records("<div class='card'></div>", "div.card", {"missing": "span.none"})
    assert recs == [{"missing": None}]


def test_gate_c_sota_mathematical_invariant() -> None:
    ext = HybridDOMRecordExtractor()
    deep_html = '<div class="outer"><div class="l1"><div class="l2">Deep Text</div></div></div>'
    hits = ext.find_all_elements(deep_html, "div.outer")
    assert len(hits) == 1
    assert ext.strip_tags(hits[0][2]) == "Deep Text"


def test_gate_d_latency_and_memory_leak_guard() -> None:
    ext = HybridDOMRecordExtractor()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(300):
        ext.extract_records(CATALOG_HTML, "div.product-card", {"name": "a.prod-link"})
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

