"""Locked 5-Gate Verification Suite for TAB 68: Multi-Worker Deep Site Crawler & 8-Pillar Orchestrator."""
import asyncio
from pathlib import Path
import time
import tracemalloc
from typing import Tuple


from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.crawler.deep_crawler import DeepSiteCrawler




SITE_GRAPH = {
    "https://docs.io/start": (
        200,
        """<html><body><article><h1>Cortexa Documentation</h1>
        <p>Comprehensive guide to autonomous web extraction and stealth browsing.</p>
        <a href="/pricing/h100">H100 GPU Pricing Guide</a>
        <a href="/mirror">Mirror Page</a>
        <a href="/blocked">Blocked Page</a></article></body></html>""",
    ),
    "https://docs.io/pricing/h100": (
        200,
        """<html><body><article><h1>H100 GPU Pricing</h1>
        <p>Enterprise H100 clusters cost $2.49 per hour with instant provisioning and SLA guarantees.</p></article></body></html>""",
    ),
    "https://docs.io/mirror": (
        200,
        """<html><body><article><h1>Cortexa Documentation</h1>
        <p>Comprehensive guide to autonomous web extraction and stealth browsing.</p></article></body></html>""",
    ),
    "https://docs.io/blocked": (
        200,
        """<html><body>Pardon our interruption... Please verify you are a human</body></html>""",
    ),
}




async def _graph_fetcher(url: str) -> Tuple[int, str]:
    return SITE_GRAPH.get(url, (404, ""))




def test_gate_a_functional_happy_path() -> None:
    crawler = DeepSiteCrawler(_graph_fetcher)
    summary = asyncio.run(crawler.crawl(["https://docs.io/start"], query="h100 pricing", max_pages=10))
    urls = [p.url for p in summary.pages]
    assert "https://docs.io/start" in urls
    assert "https://docs.io/pricing/h100" in urls
    assert summary.total_chunks >= 2
    crawler.close()




def test_gate_b_edge_case_and_adversarial() -> None:
    crawler = DeepSiteCrawler(_graph_fetcher)
    summary = asyncio.run(crawler.crawl(["https://docs.io/start"], query="h100 pricing", max_pages=10))
    assert "https://docs.io/blocked" in summary.quarantined_urls
    assert summary.duplicates_skipped >= 1
    crawler.close()




def test_gate_c_sota_mathematical_invariant() -> None:
    crawler = DeepSiteCrawler(_graph_fetcher)
    summary = asyncio.run(crawler.crawl(["https://docs.io/start"], query="h100 pricing", max_pages=10))
    prob_sum = sum(p.dataman_probability for p in summary.pages)
    assert abs(prob_sum - 1.0) < 1e-4
    crawler.close()




def test_gate_d_latency_and_memory_leak_guard() -> None:
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(40):
        c = DeepSiteCrawler(_graph_fetcher)
        asyncio.run(c.crawl(["https://docs.io/start"], query="h100", max_pages=4))
        c.close()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 1000.0
    assert peak_bytes < 2_097_152




def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
