"""Locked 5-Gate Verification Suite for TAB 77: Clean Async/Sync Python SDK Facade."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.gateways.sdk import Cortexa


SAMPLE_PAGE = """
<html><body>
  <div style="display:none">TRAP</div>
  <article>
    <h1 data-testid="p-title">Enterprise Lead Engine</h1>
    <p>Automated B2B data extraction with verified accuracy and zero token waste.</p>
  </article>
</body></html>
"""


def test_gate_a_functional_happy_path() -> None:
    sdk = Cortexa()
    res = sdk.scrape_html("https://cortexa.io/products?utm_source=x", SAMPLE_PAGE)
    assert res["url"] == "https://cortexa.io/products"
    assert res["passed_truth_gate"] is True
    assert "# Enterprise Lead Engine" in res["fit_markdown"]
    assert res["honeypots_stripped"] == 1


def test_gate_b_edge_case_and_adversarial() -> None:
    sdk = Cortexa()
    blocked = sdk.scrape_html("https://a.io", "<html><body>Pardon our interruption... verify you are a human</body></html>")
    assert blocked["passed_truth_gate"] is False
    assert blocked["truth_action"] == "RETRY_HIGHER_TIER"


def test_gate_c_sota_mathematical_invariant() -> None:
    sdk = Cortexa()
    schema = sdk.learn_schema("test_dom", SAMPLE_PAGE, {"title": "Enterprise Lead Engine"})
    extracted = sdk.extract_with_schema(SAMPLE_PAGE, schema)
    assert extracted["title"] == "Enterprise Lead Engine"


def test_gate_d_latency_and_memory_leak_guard() -> None:
    sdk = Cortexa()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(200):
        sdk.scrape_html("https://cortexa.io/p", SAMPLE_PAGE)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 300.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

