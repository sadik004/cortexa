"""Locked 5-Gate Verification Suite for TAB 32: Saccadic Visual Saliency & Circadian Fatigue."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.kinematics.saccadic_fatigue import DOMTelemetryAuditor, SaccadicAndFatigueModel, SaliencyCandidate


def test_gate_a_functional_happy_path() -> None:
    model = SaccadicAndFatigueModel()
    f_fresh = model.compute_fatigue_multiplier(active_minutes=0.0, local_hour=14.0)
    f_tired = model.compute_fatigue_multiplier(active_minutes=120.0, local_hour=3.0)
    assert f_fresh == 1.0
    assert 1.35 <= f_tired <= 1.65

    cands = [
        SaliencyCandidate("footer_link", 100, 1800, 60, 20, contrast_score=0.3, is_interactive=True),
        SaliencyCandidate("hero_cta", 300, 220, 180, 52, contrast_score=0.95, is_interactive=True),
    ]
    ranked = model.rank_saccadic_fixations(cands, top_k=2)
    assert ranked[0]["element_id"] == "hero_cta"
    assert ranked[0]["saliency_score"] > ranked[1]["saliency_score"]


def test_gate_b_edge_case_and_adversarial() -> None:
    auditor = DOMTelemetryAuditor()
    auditor.record_event("mousemove", "DIV", timestamp_ms=10.0)
    auditor.record_event("mousedown", "BUTTON", timestamp_ms=25.0)
    assert auditor.audit()["status"] == "PASSED"
    auditor.record_event("mouseup", "BUTTON", timestamp_ms=18.0)
    rep = auditor.audit()
    assert rep["status"] == "FAILED" and rep["anomalies_detected"] == 1


def test_gate_c_sota_mathematical_invariant() -> None:
    model = SaccadicAndFatigueModel()
    multipliers = [model.compute_fatigue_multiplier(m, local_hour=14.0) for m in [0, 30, 60, 120, 240]]
    for i in range(1, len(multipliers)):
        assert multipliers[i] > multipliers[i - 1]
        assert multipliers[i] <= 1.65


def test_gate_d_latency_and_memory_leak_guard() -> None:
    model = SaccadicAndFatigueModel()
    cands = [SaliencyCandidate(f"el_{i}", i * 20.0, i * 30.0, 100.0, 30.0) for i in range(15)]
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(400):
        model.rank_saccadic_fixations(cands, top_k=5)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

