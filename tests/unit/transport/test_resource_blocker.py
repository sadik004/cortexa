"""Locked 5-Gate Verification Suite for TAB 40: Bandwidth Tracker & Resource Blocker."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.transport.resource_blocker import BandwidthResourceBlocker


def test_gate_a_functional_happy_path() -> None:
    blocker = BandwidthResourceBlocker(allow_images=False)
    assert blocker.should_block("https://shop.com/index.html", "document") is False
    assert blocker.should_block("https://shop.com/api/items", "xhr") is False
    assert blocker.should_block("https://shop.com/banner.webp", "image") is True
    assert blocker.should_block("https://www.googletagmanager.com/gtm.js", "script") is True
    assert blocker.summary()["blocked_count"] == 2


def test_gate_b_edge_case_and_adversarial() -> None:
    blocker = BandwidthResourceBlocker(allow_images=False)
    assert blocker.should_block("https://challenges.cloudflare.com/cdn-cgi/challenge-platform/h/b/logo.png", "image") is False
    assert blocker.should_block("https://geo.captcha-delivery.com/captcha/check.jpg", "image") is False
    img_allowed = BandwidthResourceBlocker(allow_images=True)
    assert img_allowed.should_block("https://shop.com/prod.jpg", "image") is False
    assert img_allowed.should_block("https://shop.com/font.woff2", "font") is True


def test_gate_c_sota_mathematical_invariant() -> None:
    blocker = BandwidthResourceBlocker()
    blocker.should_block("https://cdn.site.com/intro.mp4", "media")
    blocker.should_block("https://hotjar.com/track", "script")
    rep = blocker.summary()
    assert rep["estimated_bytes_saved"] == 1_535_000
    assert rep["block_ratio"] == 1.0


def test_gate_d_latency_and_memory_leak_guard() -> None:
    blocker = BandwidthResourceBlocker()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        blocker.should_block("https://doubleclick.net/pixel.gif", "image")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 150.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

