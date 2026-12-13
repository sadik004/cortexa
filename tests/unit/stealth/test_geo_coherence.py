"""Locked 5-Gate Verification Suite for TAB 96: Proxy Geo-Coherence Engine."""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.geo_coherence import (
    COUNTRY_GEO_REGISTRY,
    GeoCoherenceContext,
    ProxyGeoCoherenceEngine,
)


def test_proxy_geo_coherence_engine_synchronizes_locale_tz_and_gps() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 11 specification document."""
    eng = ProxyGeoCoherenceEngine()
    de_ctx = eng.resolve_geo_context("DE", session_seed=101)
    assert de_ctx.country_code == "DE"
    assert de_ctx.timezone_id == "Europe/Berlin"
    assert de_ctx.primary_locale == "de-DE"
    assert de_ctx.accept_language_header.startswith("de-DE,de;q=0.9")
    assert 52.49 <= de_ctx.latitude <= 52.55
    assert de_ctx.utc_offset_minutes == -60

    js = eng.build_geo_injection_script(de_ctx)
    assert "Europe/Berlin" in js
    assert "getTimezoneOffset" in js

    fallback = eng.resolve_geo_context("ZZ", session_seed=101)
    assert fallback.country_code == "US"
    assert fallback.timezone_id == "America/New_York"


def test_gate_a_instantiation_and_registry_completeness() -> None:
    eng = ProxyGeoCoherenceEngine()
    assert isinstance(eng, ProxyGeoCoherenceEngine)
    assert len(COUNTRY_GEO_REGISTRY) >= 9
    for cc in ["US", "GB", "DE", "FR", "JP", "SG", "BD", "CA", "AU"]:
        assert cc in COUNTRY_GEO_REGISTRY
        tz, locale, lat, lon, offset = COUNTRY_GEO_REGISTRY[cc]
        assert isinstance(tz, str) and len(tz) > 0
        assert "-" in locale
        assert -90.0 <= lat <= 90.0
        assert -180.0 <= lon <= 180.0
        assert isinstance(offset, int)


def test_gate_b_deterministic_micro_jitter_gps() -> None:
    eng = ProxyGeoCoherenceEngine()
    ctx1 = eng.resolve_geo_context("US", session_seed=42)
    ctx2 = eng.resolve_geo_context("US", session_seed=42)
    assert ctx1.latitude == ctx2.latitude
    assert ctx1.longitude == ctx2.longitude
    assert ctx1.accuracy_meters == ctx2.accuracy_meters

    ctx3 = eng.resolve_geo_context("US", session_seed=9999)
    assert (ctx1.latitude != ctx3.latitude) or (ctx1.longitude != ctx3.longitude)
    assert abs(ctx1.latitude - ctx3.latitude) <= 0.02
    assert abs(ctx1.longitude - ctx3.longitude) <= 0.02


def test_gate_c_accept_language_quality_factors_monotonic() -> None:
    eng = ProxyGeoCoherenceEngine()
    ctx_jp = eng.resolve_geo_context("JP", session_seed=777)
    assert ctx_jp.primary_locale == "ja-JP"
    assert "ja" in ctx_jp.languages
    assert "en-US" in ctx_jp.languages
    assert "en" in ctx_jp.languages

    header = ctx_jp.accept_language_header
    parts = header.split(",")
    assert len(parts) >= 2
    assert parts[0] == "ja-JP"

    # Verify q-values decrease monotonically
    q_vals = [1.0]
    for p in parts[1:]:
        assert ";q=" in p
        _, q_str = p.split(";q=")
        q_vals.append(float(q_str))

    for i in range(len(q_vals) - 1):
        assert q_vals[i] >= q_vals[i + 1]


def test_gate_d_latency_and_fallback_resilience() -> None:
    eng = ProxyGeoCoherenceEngine()
    for unknown in ["", "UNKNOWN", "XX", "99", None]:
        ctx = eng.resolve_geo_context(unknown, session_seed=123)
        assert isinstance(ctx, GeoCoherenceContext)
        assert ctx.country_code == "US"
        assert ctx.timezone_id == "America/New_York"
        assert ctx.primary_locale == "en-US"
        assert ctx.utc_offset_minutes == 300

    js = eng.build_geo_injection_script(ctx)
    assert "Object.defineProperty(navigator, 'language'" in js
    assert "Date.prototype.getTimezoneOffset" in js
    assert "Intl.DateTimeFormat.prototype.resolvedOptions" in js

    # Latency and memory leak check
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(500):
        _ = eng.resolve_geo_context("DE", session_seed=i)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 150.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
