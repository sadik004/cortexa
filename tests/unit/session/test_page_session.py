"""Locked 5-Gate Verification Suite for TAB 48: Unified Biomechanical PageSession Orchestrator."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.session.page_session import BiomechanicalPageSession
from cortexa.session.selector_resolver import DOMCandidateElement

DOM_CANDS = [
    DOMCandidateElement("input#search-box-v2", "input", element_id="search-box-v2", aria_label="Search Query"),
    DOMCandidateElement("button#submit-btn-v2", "button", element_id="submit-btn-v2", text="Search"),
]


def test_gate_a_functional_happy_path() -> None:
    sess = BiomechanicalPageSession(seed=42)
    fill_res = sess.human_fill("#search-box-v1", "Stealth Scraper", DOM_CANDS)
    assert fill_res["healed_selector"] == "input#search-box-v2"
    assert fill_res["reconstructed_text"] == "Stealth Scraper"
    assert fill_res["keystroke_events_count"] >= 30

    click_res = sess.human_click("#submit-btn-v1", DOM_CANDS)
    assert click_res["healed_selector"] == "button#submit-btn-v2"
    assert click_res["teleport_click_ratio"] == 0.0
    assert click_res["is_trusted_cdp"] is True


def test_gate_b_edge_case_and_adversarial() -> None:
    sess = BiomechanicalPageSession(seed=42)
    with pytest.raises(LookupError, match="Could not resolve"):
        sess.human_click("#nonexistent-modal-xyz", DOM_CANDS)


def test_gate_c_sota_mathematical_invariant() -> None:
    sess = BiomechanicalPageSession(seed=42)
    sc = sess.human_scroll(total_delta_y=1000.0)
    assert abs(sc["total_scrolled_px"] - 1000.0) < 0.1
    assert sc["scroll_speed_variance"] > 1000.0


def test_gate_d_latency_and_memory_leak_guard() -> None:
    sess = BiomechanicalPageSession(seed=42)
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(150):
        sess.human_click("#submit-btn-v1", DOM_CANDS)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 300.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

