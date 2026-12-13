"""Locked 5-Gate Verification Suite for TAB 45: 3-Tier Semantic & Fuzzy Selector Resolver."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.session.selector_resolver import DOMCandidateElement, ThreeTierSelectorResolver

CANDIDATES = [
    DOMCandidateElement(
        css_selector="button.css-99x#checkout-submit-button-v2",
        tag="button",
        element_id="checkout-submit-button-v2",
        data_testid="submit-order",
        aria_label="Complete Purchase",
        role="button",
        text="Buy Now",
    ),
    DOMCandidateElement(
        css_selector="a#nav-home",
        tag="a",
        element_id="nav-home",
        text="Home",
    ),
]


def test_gate_a_functional_happy_path() -> None:
    resolver = ThreeTierSelectorResolver(fuzzy_threshold=0.62)
    r_exact = resolver.resolve("#nav-home", CANDIDATES)
    assert r_exact.strategy == "TIER_1_EXACT" and r_exact.confidence == 1.0

    r_sem = resolver.resolve("#old-buy-btn", CANDIDATES, semantic_hint="Complete Purchase")
    assert r_sem.strategy == "TIER_2_SEMANTIC"
    assert r_sem.healed_selector == "button.css-99x#checkout-submit-button-v2"

    r_fuzzy = resolver.resolve("#checkout-submit-btn-v1", CANDIDATES)
    assert r_fuzzy.strategy == "TIER_3_FUZZY"
    assert r_fuzzy.confidence >= 0.70


def test_gate_b_edge_case_and_adversarial() -> None:
    with pytest.raises(ValueError, match="fuzzy_threshold"):
        ThreeTierSelectorResolver(fuzzy_threshold=0.0)
    resolver = ThreeTierSelectorResolver(fuzzy_threshold=0.75)
    res = resolver.resolve("#completely-unrelated-widget-xyz", CANDIDATES)
    assert res.strategy == "UNRESOLVED" and res.confidence == 0.0


def test_gate_c_sota_mathematical_invariant() -> None:
    resolver = ThreeTierSelectorResolver(fuzzy_threshold=0.62)
    first = resolver.resolve("#checkout-submit-btn-v1", CANDIDATES)
    assert first.strategy == "TIER_3_FUZZY"
    second = resolver.resolve("#checkout-submit-btn-v1", CANDIDATES)
    assert second.strategy == "TIER_1_EXACT" and second.confidence == 0.99


def test_gate_d_latency_and_memory_leak_guard() -> None:
    resolver = ThreeTierSelectorResolver()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(400):
        resolver.resolve("#checkout-submit-btn-v1", CANDIDATES)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

