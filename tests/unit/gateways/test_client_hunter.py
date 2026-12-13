"""Locked 5-Gate Verification Suite for TAB 83: Zero-Pitch Proof & Marketplace Client Hunter."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.gateways.client_hunter import ZeroPitchClientHunterEngine


SAMPLE_JOB = (
    "Urgent: Need Python expert to scrape https://med-directory.io/clinics "
    "and push leads into GoHighLevel via n8n. Cloudflare Turnstile is blocking us. Budget $750."
)


def test_gate_a_functional_happy_path() -> None:
    hunter = ZeroPitchClientHunterEngine()
    records = [{"company": f"Clinic {i}", "email": f"info{i}@clinic.io"} for i in range(20)]
    pkg = hunter.build_zero_pitch_proof_package(SAMPLE_JOB, records, visible_rows=5)
    assert pkg.target_url == "https://med-directory.io/clinics"
    assert "cloudflare" in pkg.detected_signals
    assert "gohighlevel" in pkg.detected_signals
    assert pkg.visible_rows_count == 5
    assert pkg.masked_rows_count == 15
    assert "already bypassed" in pkg.closing_pitch_en


def test_gate_b_edge_case_and_adversarial() -> None:
    hunter = ZeroPitchClientHunterEngine()
    opp = hunter.analyze_opportunity("Simple post without link or budget")
    assert opp["target_url"] is None
    assert opp["estimated_budget_usd"] == 0.0


def test_gate_c_sota_mathematical_invariant() -> None:
    hunter = ZeroPitchClientHunterEngine()
    records = [{"company": f"C{i}", "email": f"u{i}@c.io"} for i in range(10)]
    pkg = hunter.build_zero_pitch_proof_package(SAMPLE_JOB, records, visible_rows=3)
    assert pkg.visible_rows_count + pkg.masked_rows_count == pkg.total_extracted == 10
    assert pkg.opportunity_score >= 10.0


def test_gate_d_latency_and_memory_leak_guard() -> None:
    hunter = ZeroPitchClientHunterEngine()
    records = [{"company": f"C{i}", "email": f"u{i}@c.io"} for i in range(30)]
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(200):
        hunter.build_zero_pitch_proof_package(SAMPLE_JOB, records, visible_rows=10)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

