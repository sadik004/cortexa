"""Locked 5-Gate Verification Suite for TAB 105: Gateway-Safe Resource Filter & Residential Proxy Bandwidth Optimizer."""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.runtime.bandwidth_saver import (
    AntiBotSafeBandwidthSaver,
    BLOCKED_EXTENSIONS,
    BLOCKED_RESOURCE_TYPES,
    BLOCKED_TRACKER_DOMAINS,
    PROTECTED_SECURITY_TOKENS,
    RouteInterceptionDecision,
)


def test_antibot_safe_bandwidth_saver_preserves_challenges_and_blocks_bloat() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 11 specification document."""
    saver = AntiBotSafeBandwidthSaver(block_images=True)

    cf_img = saver.evaluate_request(
        "https://challenges.cloudflare.com/turnstile/v0/logo.png", resource_type="image"
    )
    assert cf_img.allow is True
    assert cf_img.reason == "PROTECTED_CHALLENGE_ASSET"

    vid = saver.evaluate_request("https://cdn.example.com/promo.mp4", resource_type="media")
    assert vid.allow is False
    assert vid.estimated_saved_kb == 350.0

    img = saver.evaluate_request("https://cdn.example.com/banner.jpg", resource_type="image")
    assert img.allow is False
    assert saver.total_saved_kb >= 445.0


def test_gate_a_challenge_asset_preservation_invariant() -> None:
    saver = AntiBotSafeBandwidthSaver(block_images=True)

    # All security challenge tokens must bypass blocking even if matching blocked types/extensions
    test_urls = [
        ("https://challenges.cloudflare.com/cdn-cgi/challenge-platform/h/g/orchestrate/chl_api/v1", "script"),
        ("https://geo.captcha-delivery.com/captcha/?initialCid=AHrlqAAAAAMA", "document"),
        ("https://client.datadome.co/tags.js", "script"),
        ("https://kasada.io/198cd/kpsdk.js", "script"),
        ("https://collector-px-cloud.net/api/v2/collector", "xhr"),
        ("https://hcaptcha.com/1/api.js", "script"),
        ("https://www.google.com/recaptcha/api.js", "script"),
        ("https://example.com/assets/datadome.mp4", "media"),  # Token in URL overrides media blocking
    ]
    for url, res_type in test_urls:
        decision = saver.evaluate_request(url, resource_type=res_type)
        assert decision.allow is True, f"Failed to allow challenge asset: {url}"
        assert decision.reason == "PROTECTED_CHALLENGE_ASSET"


def test_gate_b_tracker_and_extension_blocking_invariants() -> None:
    saver = AntiBotSafeBandwidthSaver(block_images=False)

    # Tracker domains
    t1 = saver.evaluate_request("https://www.google-analytics.com/analytics.js", resource_type="script")
    assert t1.allow is False
    assert t1.reason == "BLOCKED_ANALYTICS_TRACKER"
    assert t1.estimated_saved_kb == 45.0

    # Blocked resource types (font)
    f1 = saver.evaluate_request("https://fonts.example.com/roboto", resource_type="font")
    assert f1.allow is False
    assert f1.reason == "BLOCKED_RESOURCE_TYPE_FONT"
    assert f1.estimated_saved_kb == 85.0

    # Blocked extensions with query parameters
    ext1 = saver.evaluate_request("https://cdn.example.com/video.mp4?token=123", resource_type="other")
    assert ext1.allow is False
    assert ext1.reason == "BLOCKED_HEAVY_EXTENSION"
    assert ext1.estimated_saved_kb == 120.0


def test_gate_c_image_blocking_toggle_and_essential_passthrough() -> None:
    # block_images=False allows normal images
    saver_allow_img = AntiBotSafeBandwidthSaver(block_images=False)
    img_ok = saver_allow_img.evaluate_request("https://example.com/hero.png", resource_type="image")
    assert img_ok.allow is True
    assert img_ok.reason == "ESSENTIAL_RESOURCE"

    # Essential document and script requests must pass through
    doc = saver_allow_img.evaluate_request("https://example.com/dashboard", resource_type="document")
    assert doc.allow is True
    assert doc.reason == "ESSENTIAL_RESOURCE"

    xhr = saver_allow_img.evaluate_request("https://api.example.com/data", resource_type="xhr")
    assert xhr.allow is True
    assert xhr.reason == "ESSENTIAL_RESOURCE"


def test_gate_d_evaluation_throughput_and_zero_memory_leak() -> None:
    saver = AntiBotSafeBandwidthSaver(block_images=True)
    urls = [
        ("https://challenges.cloudflare.com/turnstile", "script"),
        ("https://example.com/banner.jpg", "image"),
        ("https://cdn.example.com/promo.mp4", "media"),
        ("https://google-analytics.com/collect", "beacon"),
        ("https://example.com/api/v1/user", "xhr"),
    ]

    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(200):
        for u, r in urls:
            _ = saver.evaluate_request(u, r)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert elapsed_ms < 150.0
    assert peak_bytes < 524_288


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
