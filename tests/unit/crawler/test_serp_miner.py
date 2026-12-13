"""Locked 5-Gate Verification Suite for TAB 66: SERP Suggest, PAA, AIO & Cannibalization Miner."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.crawler.serp_miner import SERPAndAIOIntelligenceMiner

SERP_SAMPLE = """
<html><body>
  <div data-aio="true">
    <p>Top stealth browser engines compared for enterprise scraping.</p>
    <a href="https://competitor.io/blog">Comp</a>
    <a href="https://docs.cortexa.io/stealth">Cortexa</a>
  </div>
  <div data-q="What is JA4 TLS fingerprinting?"><span>JA4 hashes TLS ClientHello cipher suites and extensions.</span></div>
  <div data-q="How does SimHash deduplication work?"><span>SimHash computes 64-bit locality-sensitive fingerprints.</span></div>
</body></html>
"""


def test_gate_a_functional_happy_path() -> None:
    miner = SERPAndAIOIntelligenceMiner()
    sug = miner.parse_autocomplete_response('["cortexa", ["cortexa python", "cortexa mcp server"]]')
    assert sug == ["cortexa python", "cortexa mcp server"]

    paa = miner.extract_paa_from_html(SERP_SAMPLE)
    assert len(paa) == 2
    assert paa[0].question == "What is JA4 TLS fingerprinting?"
    assert "ClientHello" in paa[0].answer_snippet


def test_gate_b_edge_case_and_adversarial() -> None:
    miner = SERPAndAIOIntelligenceMiner()
    aio = miner.audit_ai_overview_html(SERP_SAMPLE, "stealth scraping", "cortexa.io", ["competitor.io"])
    assert aio.aio_present is True
    assert aio.brand_cited is True
    assert aio.brand_rank == 2
    assert aio.competitor_hits["competitor.io"] == [1]

    no_aio = miner.audit_ai_overview_html("<html><body>No AIO</body></html>", "q", "cortexa.io")
    assert no_aio.aio_present is False and no_aio.brand_rank is None


def test_gate_c_sota_mathematical_invariant() -> None:
    miner = SERPAndAIOIntelligenceMiner()
    rep = miner.compute_serp_cannibalization(
        "web scraper python",
        "python scraping tool",
        ["https://a.io/1", "https://a.io/2", "https://a.io/3"],
        ["https://a.io/1?utm_source=x", "https://a.io/2/", "https://a.io/4"],
        threshold=0.40,
    )
    assert rep.jaccard_similarity == 0.5
    assert rep.is_cannibalized is True
    assert len(rep.shared_urls) == 2


def test_gate_d_latency_and_memory_leak_guard() -> None:
    miner = SERPAndAIOIntelligenceMiner()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(300):
        miner.extract_paa_from_html(SERP_SAMPLE)
        miner.audit_ai_overview_html(SERP_SAMPLE, "q", "cortexa.io")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

