"""Locked 5-Gate Verification Suite for TAB 90: Pre-Flight Readiness & Header Inspection Auditor."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.security_auditor import (
    PreFlightSecurityAuditor,
    StealthProbeInput,
)


def test_preflight_security_auditor_catches_leaks_and_wafs() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 10 specification document."""
    auditor = PreFlightSecurityAuditor()
    clean_probe = StealthProbeInput()
    report_ok = auditor.audit_stealth_state(
        clean_probe,
        response_headers={"Server": "cloudflare", "CF-Ray": "89abc-SIN"},
    )
    assert report_ok.ready_for_production is True
    assert report_ok.trust_score == 1.0
    assert report_ok.detected_waf_shields == ["cloudflare"]

    leaky_probe = StealthProbeInput(
        webdriver_flag=True,
        webgl_renderer="Google SwiftShader",
        webrtc_local_ips=["192.168.1.25"],
    )
    report_bad = auditor.audit_stealth_state(leaky_probe)
    assert report_bad.ready_for_production is False
    assert report_bad.trust_score < 0.6
    assert "NAVIGATOR_WEBDRIVER_EXPOSED" in report_bad.failed_checks
    assert "SWIFTSHADER_SOFTWARE_GPU_LEAK" in report_bad.failed_checks
    assert "WEBRTC_RFC1918_LOCAL_IP_LEAK" in report_bad.failed_checks


def test_gate_a_functional_happy_path() -> None:
    auditor = PreFlightSecurityAuditor()
    clean_probe = StealthProbeInput()
    report_ok = auditor.audit_stealth_state(
        clean_probe,
        response_headers={"Server": "cloudflare", "CF-Ray": "89abc-SIN"},
    )
    assert report_ok.ready_for_production is True
    assert report_ok.trust_score == 1.0
    assert report_ok.detected_waf_shields == ["cloudflare"]


def test_gate_b_edge_case_and_adversarial() -> None:
    auditor = PreFlightSecurityAuditor()
    leaky_probe = StealthProbeInput(
        webdriver_flag=True,
        webgl_renderer="Google SwiftShader",
        webrtc_local_ips=["192.168.1.25"],
    )
    report_bad = auditor.audit_stealth_state(leaky_probe)
    assert report_bad.ready_for_production is False
    assert report_bad.trust_score < 0.6
    assert "NAVIGATOR_WEBDRIVER_EXPOSED" in report_bad.failed_checks
    assert "SWIFTSHADER_SOFTWARE_GPU_LEAK" in report_bad.failed_checks
    assert "WEBRTC_RFC1918_LOCAL_IP_LEAK" in report_bad.failed_checks

    # Test all 7 leak checks simultaneously
    worst_probe = StealthProbeInput(
        webdriver_flag=True,
        user_agent="Mozilla/5.0 HeadlessChrome/131.0",
        webgl_renderer="llvmpipe (LLVM 15.0.7, 256 bits)",
        worker_renderer_matches=False,
        media_device_count=0,
        webrtc_local_ips=["10.0.0.1"],
        cdp_runtime_enabled=True,
    )
    report_worst = auditor.audit_stealth_state(worst_probe)
    assert report_worst.ready_for_production is False
    assert report_worst.trust_score == 0.0
    assert len(report_worst.failed_checks) == 7


def test_gate_c_sota_mathematical_invariant() -> None:
    auditor = PreFlightSecurityAuditor()
    # Test all WAF headers detection
    hdrs = {
        "Server": "cloudflare",
        "CF-Ray": "ray-123",
        "X-DataDome": "protected",
        "X-KPSDK-CT": "challenge",
        "Set-Cookie": "foo=bar; _abck=token123",
    }
    rep = auditor.audit_stealth_state(StealthProbeInput(), response_headers=hdrs)
    assert sorted(rep.detected_waf_shields) == ["akamai", "cloudflare", "datadome", "kasada"]
    assert rep.ready_for_production is True
    assert rep.trust_score == 1.0


def test_gate_d_latency_and_memory_leak_guard() -> None:
    auditor = PreFlightSecurityAuditor()
    probe = StealthProbeInput()
    hdrs = {"Server": "cloudflare", "CF-Ray": "abc"}
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        auditor.audit_stealth_state(probe, hdrs)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

