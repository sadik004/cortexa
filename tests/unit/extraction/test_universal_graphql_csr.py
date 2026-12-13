"""Locked 5-Gate Verification Suite for TAB 94: Universal GraphQL & CSR Engine.

Verifies Universal GraphQL Deep Engine, SSR-vs-CSR Drift Detector & NLP Action Compiler.
"""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc

import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.extraction.universal_graphql_csr import (
    CSRDriftVerdict,
    UniversalBrowserStep,
    UniversalGraphQLAndCSREngine,
)


def test_universal_graphql_depth_batching_drift_and_nlp() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 10 specification document."""
    eng = UniversalGraphQLAndCSREngine()

    q = 'query { user(filter: "{{ignored_braces}}") { profile { id } } }'
    assert eng.calculate_graphql_depth(q) == 3

    batched = eng.build_aliased_batch_query("BatchItems", "product", ["p1", "p2"], ("id", "price"))
    assert 'item_0: product(id: "p1") { id price }' in batched
    assert 'item_1: product(id: "p2") { id price }' in batched

    suggestions = eng.extract_clairvoyance_suggestions(
        ['Cannot query field "usr" on type "Query". Did you mean "user" or "users"?']
    )
    assert suggestions == ["user", "users"]

    drift = eng.analyze_ssr_csr_drift(
        "<html><body><div id='app'>Loading</div></body></html>",
        "<html><body><div id='app'><h1>Product Catalog</h1><p>Price $99 Stock Available</p></div></body></html>",
    )
    assert drift.requires_browser is True
    assert drift.drift_score > 0.5

    steps = eng.compile_natural_instruction(
        "Open https://example.com/login and then type 'admin@example.com' into '#email' then click '#submit' and then extract data"
    )
    assert [s.action for s in steps] == ["NAVIGATE", "TYPE", "CLICK", "EXTRACT"]
    assert steps[1].value == "admin@example.com"


def test_gate_a_functional_happy_path() -> None:
    """Gate A: Validates GraphQL depth, aliased batching, suggestion recovery, drift, and NLP."""
    eng = UniversalGraphQLAndCSREngine()

    q = 'query { user(filter: "{{ignored_braces}}") { profile { id } } }'
    assert eng.calculate_graphql_depth(q) == 3

    batched = eng.build_aliased_batch_query("BatchItems", "product", ["p1", "p2"], ("id", "price"))
    assert 'item_0: product(id: "p1") { id price }' in batched
    assert 'item_1: product(id: "p2") { id price }' in batched

    suggestions = eng.extract_clairvoyance_suggestions(
        ['Cannot query field "usr" on type "Query". Did you mean "user" or "users"?']
    )
    assert suggestions == ["user", "users"]

    drift = eng.analyze_ssr_csr_drift(
        "<html><body><div id='app'>Loading</div></body></html>",
        "<html><body><div id='app'><h1>Product Catalog</h1><p>Price $99 Stock Available</p></div></body></html>",
    )
    assert drift.requires_browser is True
    assert drift.drift_score > 0.5

    steps = eng.compile_natural_instruction(
        "Open https://example.com/login and then type 'admin@example.com' into '#email' then click '#submit' and then extract data"
    )
    assert [s.action for s in steps] == ["NAVIGATE", "TYPE", "CLICK", "EXTRACT"]
    assert steps[1].value == "admin@example.com"


def test_gate_b_edge_case_and_adversarial() -> None:
    """Gate B: Tests depth with comment/string traps, drift edge cases, and empty inputs."""
    eng = UniversalGraphQLAndCSREngine()

    # Comment & String traps for depth
    query_with_comment = """
    query {
        # { { { nested comment braces } } }
        user {
            name
        }
    }
    """
    assert eng.calculate_graphql_depth(query_with_comment) == 2

    # Closing braces before opening
    assert eng.calculate_graphql_depth("} } query { a }") == 1
    assert eng.calculate_graphql_depth("") == 0

    # Drift edge cases: Empty SSR with populated CSR
    d_empty_ssr = eng.analyze_ssr_csr_drift("", "<div>Rich Dynamic Content App Loaded</div>")
    assert d_empty_ssr.requires_browser is True
    assert d_empty_ssr.drift_score == 1.0

    # Identical SSR and CSR
    d_same = eng.analyze_ssr_csr_drift("<h1>Static Header</h1>", "<h1>Static Header</h1>")
    assert d_same.requires_browser is False
    assert d_same.drift_score == 0.0

    # Both empty
    d_both_empty = eng.analyze_ssr_csr_drift("", "")
    assert d_both_empty.requires_browser is False
    assert d_both_empty.drift_score == 0.0

    # NLP with empty or unknown action
    assert eng.compile_natural_instruction("") == []
    assert eng.compile_natural_instruction("random gibberish phrase") == []


def test_gate_c_sota_mathematical_invariant() -> None:
    """Gate C: Verifies Jaccard drift score invariant [0.0, 1.0] and suggestion uniqueness."""
    eng = UniversalGraphQLAndCSREngine()

    # Invariant 1: Drift score strictly bounded in [0.0, 1.0]
    cases = [
        ("alpha beta gamma", "alpha beta delta"),
        ("one two three four five", "six seven eight nine ten"),
        ("consistent content here", "consistent content here"),
    ]
    for ssr, csr in cases:
        v = eng.analyze_ssr_csr_drift(ssr, csr)
        assert 0.0 <= v.drift_score <= 1.0

    # Invariant 2: Suggestion recovery returns unique and sorted identifiers
    msgs = [
        'Did you mean "email", "emailAddress" or "emails"?',
        'Did you mean "email"?',
    ]
    suggs = eng.extract_clairvoyance_suggestions(msgs)
    assert suggs == sorted(list(set(suggs)))
    assert suggs == ["email", "emailAddress", "emails"]

    # Invariant 3: Aliased batch query structural invariant
    batch = eng.build_aliased_batch_query("Q", "node", ["10", "20", "30"], ("f1", "f2"))
    assert batch.startswith("query Q {")
    assert batch.endswith("}")
    assert batch.count("item_") == 3


def test_gate_d_latency_and_memory_leak_guard() -> None:
    """Gate D: Enforces sub-200ms execution across 1,000 queries and bounded memory."""
    eng = UniversalGraphQLAndCSREngine()

    tracemalloc.start()
    snapshot_before = tracemalloc.take_snapshot()
    start_time = time.perf_counter()

    for i in range(1000):
        _ = eng.calculate_graphql_depth('query { a { b(arg: "val") { c { d } } } }')
        _ = eng.build_aliased_batch_query("Test", "f", [f"id_{i}"], ("a", "b"))
        _ = eng.analyze_ssr_csr_drift("<p>ssr</p>", "<p>ssr</p><span>csr</span>")
        _ = eng.compile_natural_instruction("go to http://x.com then click 'btn'")

    elapsed = time.perf_counter() - start_time
    snapshot_after = tracemalloc.take_snapshot()
    tracemalloc.stop()

    assert elapsed < 0.20, f"Execution too slow: {elapsed:.4f}s >= 0.20s"

    stats = snapshot_after.compare_to(snapshot_before, "lineno")
    net_allocated = sum(s.size_diff for s in stats if s.size_diff > 0)
    assert net_allocated < 1_500_000, f"Excess memory usage: {net_allocated} bytes"


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    """Gate E: Validates AST hygiene, zero stubs, zero forbidden mock usage across codebase."""
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
