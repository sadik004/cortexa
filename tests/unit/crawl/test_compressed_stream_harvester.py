"""Locked 5-Gate Verification Suite for TAB 115: Streaming Gzip Sitemap & Decompression-Bomb Guard."""

from __future__ import annotations

from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.crawl.compressed_stream_harvester import (
    CompressedStreamHarvester,
    SitemapParseResult,
)


def test_compressed_stream_harvester_parses_gzip_sitemaps_and_blocks_bombs() -> None:
    """Verbatim Section 7 canonical test function."""
    harvester = CompressedStreamHarvester(max_decompressed_bytes=4096)
    xml = (
        "<sitemapindex>"
        "<sitemap><loc>https://example.com/sitemap-products.xml.gz</loc></sitemap>"
        "</sitemapindex>"
        "<urlset>"
        "<url><loc>https://example.com/item/1</loc></url>"
        "<url><loc>https://example.com/item/2</loc></url>"
        "</urlset>"
    )
    gz_payload = harvester.compress_gzip(xml)
    res = harvester.parse_sitemap_payload(gz_payload)
    assert res.child_sitemaps == ["https://example.com/sitemap-products.xml.gz"]
    assert res.leaf_urls == ["https://example.com/item/1", "https://example.com/item/2"]

    bomb_caught = False
    try:
        big_gz = harvester.compress_gzip("A" * 10000)
        harvester.safe_decompress(big_gz)
    except ValueError as exc:
        bomb_caught = "max_decompressed_bytes" in str(exc)
    assert bomb_caught is True


def test_gate_a_canonical_section_7_verification() -> None:
    harvester = CompressedStreamHarvester(max_decompressed_bytes=4096)
    gz_payload = harvester.compress_gzip(
        "<sitemapindex><sitemap><loc>https://example.com/sitemap-products.xml.gz</loc></sitemap></sitemapindex>"
        "<urlset><url><loc>https://example.com/item/1</loc></url><url><loc>https://example.com/item/2</loc></url></urlset>"
    )
    res = harvester.parse_sitemap_payload(gz_payload)
    assert res.child_sitemaps == ["https://example.com/sitemap-products.xml.gz"]
    assert res.leaf_urls == ["https://example.com/item/1", "https://example.com/item/2"]
    with pytest.raises(ValueError, match="max_decompressed_bytes"):
        harvester.safe_decompress(harvester.compress_gzip("A" * 10000))


def test_gate_b_uncompressed_xml_and_raw_size_guard() -> None:
    harvester = CompressedStreamHarvester(max_decompressed_bytes=2048)
    raw_xml = b"<urlset><url><loc>https://example.com/plain</loc></url></urlset>"
    res = harvester.parse_sitemap_payload(raw_xml)
    assert isinstance(res, SitemapParseResult)
    assert res.leaf_urls == ["https://example.com/plain"]

    with pytest.raises(ValueError, match="max_decompressed_bytes"):
        harvester.safe_decompress(b"X" * 3000)


def test_gate_c_decompressed_byte_count_invariant() -> None:
    harvester = CompressedStreamHarvester(max_decompressed_bytes=8192)
    xml = "<urlset><url><loc>https://example.com/a</loc></url></urlset>"
    gz = harvester.compress_gzip(xml)
    res = harvester.parse_sitemap_payload(gz)
    assert res.decompressed_bytes == len(xml.encode("utf-8"))


def test_gate_d_latency_and_memory_leak_guard() -> None:
    harvester = CompressedStreamHarvester(max_decompressed_bytes=65536)
    gz = harvester.compress_gzip("<urlset><url><loc>https://example.com/1</loc></url></urlset>")
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(200):
        _ = harvester.parse_sitemap_payload(gz)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
