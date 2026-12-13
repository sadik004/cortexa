# File: E:\Cortexa\tests\test_tab06_shield_classifier.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.contracts.models import TransportTier
from cortexa.knowledge.shield_classifier import WAFShieldClassifier


def test_gate_a_detects_cloudflare_and_datadome_challenges() -> None:
    clf = WAFShieldClassifier()
    v_cf = clf.inspect_response(403, {"cf-mitigated": "challenge"}, "<div>cf-turnstile Just a moment...</div>")
    assert v_cf.is_challenged is True
    assert v_cf.primary_vendor == "cloudflare"
    assert v_cf.recommended_tier == TransportTier.T3_STEALTH_BROWSER
    assert v_cf.requires_browser_solve is True

    v_dd = clf.inspect_response(403, {"X-DataDome": "protected"}, "<script src='https://geo.captcha-delivery.com/captcha.js'></script>")
    assert v_dd.is_challenged is True
    assert v_dd.primary_vendor == "datadome"
    assert v_dd.requires_browser_solve is True


def test_gate_b_detects_kasada_akamai_and_perimeterx() -> None:
    clf = WAFShieldClassifier()
    v_kp = clf.inspect_response(429, {"X-KPSDK-CT": "0192a"}, "<html>Kasada Block</html>")
    assert v_kp.is_challenged is True and v_kp.primary_vendor == "kasada"

    v_px = clf.inspect_response(403, {}, "<div id='px-captcha'>Press and hold</div>")
    assert v_px.is_challenged is True and v_px.primary_vendor == "perimeterx"

    v_ak = clf.inspect_response(403, {"Server": "AkamaiGHost"}, "<html>Access Denied</html>")
    assert v_ak.is_challenged is True and v_ak.primary_vendor == "akamai"
    assert v_ak.recommended_tier == TransportTier.T2_JA4_TLS


def test_gate_c_clean_200_response_stays_on_fast_tier() -> None:
    clf = WAFShieldClassifier()
    v_ok = clf.inspect_response(200, {"Content-Type": "text/html", "Server": "cloudflare"}, "<html><h1>Welcome to Store</h1></html>")
    assert v_ok.is_challenged is False
    assert v_ok.primary_vendor == "none"
    assert v_ok.recommended_tier == TransportTier.T1_HTTP


def test_gate_d_sub_millisecond_latency() -> None:
    clf = WAFShieldClassifier()
    t0 = time.perf_counter()
    clf.inspect_response(403, {"cf-mitigated": "challenge"}, "<div>cf-turnstile</div>")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 2.0


def test_gate_e_ast_audit() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

