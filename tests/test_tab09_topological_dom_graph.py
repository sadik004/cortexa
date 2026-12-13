# File: E:\Cortexa\tests\test_tab09_topological_dom_graph.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.knowledge.topological_dom_graph import TopologicalDOMGraph


def test_gate_a_relocates_element_when_all_css_classes_and_ids_change() -> None:
    day1_html = """
    <html><body><main><div id="d1" class="css-111">
      <h2 class="title-a">Gaming Monitor</h2>
      <span class="price-tag-x99">$299.99</span>
      <button class="btn-buy-1" type="submit">Add to Cart</button>
    </div></main></body></html>
    """
    day2_html = """
    <html><body><main><div id="obf_88" class="emotion-77a">
      <h2 class="obf-h2">Gaming Monitor Pro</h2>
      <span class="obf-span-442">$279.00</span>
      <button class="obf-btn-999" type="submit">Add to Cart</button>
    </div></main></body></html>
    """
    graph = TopologicalDOMGraph()
    price_sig = graph.build_signature_for_text(day1_html, "$299.99", tag="span")
    assert price_sig is not None

    relocated = graph.relocate_in_mutated_dom(day2_html, price_sig)
    assert relocated is not None
    assert relocated["text"] == "$279.00"
    assert relocated["confidence"] >= 0.85


def test_gate_b_distinguishes_multiple_same_tag_siblings() -> None:
    html1 = "<html><body><div><span>SKU-101</span><span>$99.00</span></div></body></html>"
    html2 = "<html><body><div><span>SKU-202</span><span>$149.00</span></div></body></html>"
    graph = TopologicalDOMGraph()
    sig = graph.build_signature_for_text(html1, "$99.00", tag="span")
    assert sig is not None and sig.sibling_index == 1
    rel = graph.relocate_in_mutated_dom(html2, sig)
    assert rel is not None and rel["text"] == "$149.00"


def test_gate_c_returns_none_when_target_absent() -> None:
    graph = TopologicalDOMGraph()
    assert graph.build_signature_for_text("<div>Hello</div>", "NonExistent") is None


def test_gate_d_latency_budget() -> None:
    graph = TopologicalDOMGraph()
    html = "<html><body><main><div class='c1'><span>$10.00</span></div></main></body></html>"
    sig = graph.build_signature_for_text(html, "$10.00", tag="span")
    assert sig is not None
    t0 = time.perf_counter()
    assert graph.relocate_in_mutated_dom(html, sig) is not None
    assert (time.perf_counter() - t0) * 1000.0 < 10.0


def test_gate_e_ast_audit() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

