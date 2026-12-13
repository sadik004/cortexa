"""Locked 5-Gate Verification Suite for TAB 62: RFC 9309 Robots & Instant Site Topology Mapper."""
import asyncio
import gzip
from pathlib import Path
import time
import tracemalloc
from typing import Dict, Tuple


from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.crawler.mapper import InstantSiteMapper




ROBOTS_TXT = b"""
User-agent: *
Disallow: /admin
Sitemap: https://docs.io/sitemap-main.xml.gz
"""


SITEMAP_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://docs.io/guides/stealth-browser</loc></url>
  <url><loc>https://docs.io/admin/secret</loc></url>
</urlset>
"""


HOME_HTML = b"""
<html><body>
  <a href="/pricing">Pricing</a>
  <script>self.__BUILD_MANIFEST = {sortedPages: ["/api-reference", "/_app"]};</script>
</body></html>
"""




async def _fake_fetcher(url: str) -> Tuple[int, bytes, Dict[str, str]]:
    if url.endswith("/robots.txt"):
        return (200, ROBOTS_TXT, {})
    if url.endswith("/sitemap-main.xml.gz"):
        return (200, gzip.compress(SITEMAP_XML), {})
    if url == "https://docs.io":
        return (200, HOME_HTML, {})
    return (404, b"", {})




def test_gate_a_functional_happy_path() -> None:
    mapper = InstantSiteMapper(_fake_fetcher)
    res = asyncio.run(mapper.map_site("https://docs.io", search_query="stealth"))
    urls = [m.url for m in res]
    assert urls[0] == "https://docs.io/guides/stealth-browser"
    assert "https://docs.io/pricing" in urls
    assert "https://docs.io/api-reference" in urls




def test_gate_b_edge_case_and_adversarial() -> None:
    mapper = InstantSiteMapper(_fake_fetcher)
    res = asyncio.run(mapper.map_site("https://docs.io"))
    urls = [m.url for m in res]
    assert "https://docs.io/admin/secret" not in urls
    assert "https://docs.io/_app" not in urls




def test_gate_c_sota_mathematical_invariant() -> None:
    mapper = InstantSiteMapper(_fake_fetcher)
    res = asyncio.run(mapper.map_site("https://docs.io", search_query="api"))
    assert res[0].url == "https://docs.io/api-reference"
    assert res[0].priority_score > res[-1].priority_score




def test_gate_d_latency_and_memory_leak_guard() -> None:
    mapper = InstantSiteMapper(_fake_fetcher)
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(100):
        asyncio.run(mapper.map_site("https://docs.io", search_query="stealth"))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 300.0
    assert peak_bytes < 1_048_576




def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
