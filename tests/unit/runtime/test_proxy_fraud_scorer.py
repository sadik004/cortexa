"""Locked 5-Gate Verification Suite for TAB 103: Proxy IP Reputation, ASN Datacenter Classifier & Pre-Flight Quarantine Filter."""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.runtime.proxy_fraud_scorer import (
    KNOWN_DATACENTER_ASNS,
    ProxyFraudScorer,
    ProxyRiskVerdict,
    ProxyTelemetryInput,
)


def test_proxy_fraud_scorer_classifies_residential_vs_datacenter() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 11 specification document."""
    scorer = ProxyFraudScorer()
    res_ok = scorer.evaluate_proxy(
        ProxyTelemetryInput(
            proxy_url="http://res1:8080",
            asn=7922,
            isp_name="Comcast Cable Communications",
            total_requests=50,
            challenged_requests=1,
            avg_rtt_ms=95.0,
        )
    )
    assert res_ok.tier_classification == "RESIDENTIAL_CLEAN"
    assert res_ok.quarantine_recommended is False
    assert res_ok.fraud_score < 0.15

    dc_bad = scorer.evaluate_proxy(
        ProxyTelemetryInput(
            proxy_url="http://dc1:8080",
            asn=24940,
            isp_name="Hetzner Online GmbH",
            total_requests=20,
            challenged_requests=10,
            avg_rtt_ms=1800.0,
        )
    )
    assert dc_bad.quarantine_recommended is True
    assert dc_bad.tier_classification == "QUARANTINED"
    assert "DATACENTER_ASN_DETECTED" in dc_bad.reasons


def test_gate_a_datacenter_asn_and_isp_keyword_classification() -> None:
    scorer = ProxyFraudScorer()

    # Known ASN lookup (AWS)
    v1 = scorer.evaluate_proxy(
        ProxyTelemetryInput(proxy_url="http://aws-node:3128", asn=16509, isp_name="Amazon.com, Inc.")
    )
    assert "DATACENTER_ASN_DETECTED" in v1.reasons
    assert v1.fraud_score >= 0.55
    assert v1.tier_classification == "DATACENTER_FLAGGED"

    # Keyword lookup (cloud hosting)
    v2 = scorer.evaluate_proxy(
        ProxyTelemetryInput(proxy_url="http://vps-node:3128", asn=99999, isp_name="Budget Cloud VPS Hosting")
    )
    assert "DATACENTER_ASN_DETECTED" in v2.reasons
    assert v2.tier_classification == "DATACENTER_FLAGGED"


def test_gate_b_zero_request_boundary_and_score_clamping() -> None:
    scorer = ProxyFraudScorer()

    # Zero requests should not trigger division by zero
    v_zero = scorer.evaluate_proxy(
        ProxyTelemetryInput(proxy_url="http://res-zero:8080", asn=12345, isp_name="Residential ISP", total_requests=0)
    )
    assert v_zero.fraud_score == 0.0
    assert v_zero.tier_classification == "RESIDENTIAL_CLEAN"
    assert v_zero.quarantine_recommended is False

    # Score clamping to 1.0 even with excessive penalties
    v_max = scorer.evaluate_proxy(
        ProxyTelemetryInput(
            proxy_url="http://bad:8080",
            asn=14061,
            isp_name="DigitalOcean Cloud",
            total_requests=10,
            challenged_requests=10,
            avg_rtt_ms=3000.0,
        )
    )
    assert v_max.fraud_score == 1.0
    assert v_max.tier_classification == "QUARANTINED"
    assert v_max.quarantine_recommended is True


def test_gate_c_latency_penalty_and_custom_quarantine_threshold() -> None:
    scorer = ProxyFraudScorer()

    # High latency adds 0.15
    v_lat = scorer.evaluate_proxy(
        ProxyTelemetryInput(
            proxy_url="http://slow-res:8080",
            asn=5678,
            isp_name="Slow Residential ISP",
            total_requests=100,
            challenged_requests=0,
            avg_rtt_ms=1650.0,
        )
    )
    assert "EXCESSIVE_PROXY_LATENCY" in v_lat.reasons
    assert v_lat.fraud_score == 0.15

    # Custom threshold evaluation
    v_custom = scorer.evaluate_proxy(
        ProxyTelemetryInput(
            proxy_url="http://dc-node:8080",
            asn=14618,
            isp_name="AWS Cloud",
            total_requests=10,
            challenged_requests=0,
            avg_rtt_ms=200.0,
        ),
        quarantine_threshold=0.50,
    )
    assert v_custom.fraud_score == 0.55
    assert v_custom.quarantine_recommended is True
    assert v_custom.tier_classification == "QUARANTINED"


def test_gate_d_scoring_throughput_and_zero_memory_leak() -> None:
    scorer = ProxyFraudScorer()
    inp = ProxyTelemetryInput(
        proxy_url="http://bench:8080",
        asn=24940,
        isp_name="Hetzner Cloud",
        total_requests=50,
        challenged_requests=5,
        avg_rtt_ms=250.0,
    )

    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        _ = scorer.evaluate_proxy(inp)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert elapsed_ms < 150.0
    assert peak_bytes < 524_288


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
