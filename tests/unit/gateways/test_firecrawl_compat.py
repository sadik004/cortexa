"""Locked 5-Gate Verification Suite for TAB 78: Firecrawl & Crawl4AI Drop-In Replacement Adapter."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.gateways.firecrawl_compat import FirecrawlDropInAdapter


HTML_PAGE = """<html>
<head>
  <title>Cortexa Firecrawl Adapter</title>
  <meta name="description" content="Drop-in zero-credit scraping API" />
</head>
<body>
  <nav>Menu</nav>
  <article>
    <h1>Migration Guide</h1>
    <p>Switch from FirecrawlApp to Cortexa in one line.</p>
    <a href="/docs/quickstart">Quickstart</a>
  </article>
</body>
</html>
"""


def test_gate_a_functional_happy_path() -> None:
    app = FirecrawlDropInAdapter()
    res = app.scrape_html_compatible("https://cortexa.io/blog", HTML_PAGE)
    assert res["success"] is True
    data = res["data"]
    assert "# Migration Guide" in data["fit_markdown"]
    assert "Menu" not in data["fit_markdown"]
    assert data["links"] == ["https://cortexa.io/docs/quickstart"]
    assert data["metadata"]["title"] == "Cortexa Firecrawl Adapter"


def test_gate_b_edge_case_and_adversarial() -> None:
    app = FirecrawlDropInAdapter()
    res = app.scrape_html_compatible("https://cortexa.io", "Bad")
    assert res["data"]["links"] == []


def test_gate_c_sota_mathematical_invariant() -> None:
    app = FirecrawlDropInAdapter()
    res = app.scrape_html_compatible("https://cortexa.io", HTML_PAGE, query="Migration", token_budget=20)
    assert set(res["data"].keys()) == {"markdown", "fit_markdown", "simplified_html", "links", "metadata"}
    assert res["data"]["metadata"]["tokenReductionPct"] > 20.0


def test_gate_d_latency_and_memory_leak_guard() -> None:
    app = FirecrawlDropInAdapter()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(250):
        app.scrape_html_compatible("https://cortexa.io/blog", HTML_PAGE)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

