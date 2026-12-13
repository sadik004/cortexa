"""Locked 5-Gate Verification Suite for TAB 75: Compliance Audit Ledger & Session Replay."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.infra.audit_replay import TamperEvidentAuditAndReplayLedger


def test_gate_a_functional_happy_path() -> None:
    ledger = TamperEvidentAuditAndReplayLedger()
    e1 = ledger.append_audit_event("https://a.io", "ROBOTS_CHECK", "ALLOWED")
    e2 = ledger.append_audit_event("https://a.io/items", "EXTRACT", "CLEAN")
    assert e2.prev_hash == e1.entry_hash
    assert ledger.verify_chain_integrity() is True


def test_gate_b_edge_case_and_adversarial() -> None:
    ledger = TamperEvidentAuditAndReplayLedger()
    ledger.append_audit_event("https://a.io", "SCRAPE", "ALLOWED")
    ledger.append_audit_event("https://a.io/2", "SCRAPE", "ALLOWED")
    ledger.chain[0].compliance_status = "FORGED"
    assert ledger.verify_chain_integrity() is False


def test_gate_c_sota_mathematical_invariant() -> None:
    ledger = TamperEvidentAuditAndReplayLedger()
    ledger.record_replay_step("sess_1", "GOTO", "https://a.io", "h1")
    ledger.record_replay_step("sess_1", "CLICK", "button#submit", "h2")
    replay = ledger.get_session_replay("sess_1")
    assert len(replay) == 2 and [r["step_index"] for r in replay] == [1, 2]


def test_gate_d_latency_and_memory_leak_guard() -> None:
    ledger = TamperEvidentAuditAndReplayLedger()
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(300):
        ledger.append_audit_event(f"https://a.io/{i}", "SCRAPE", "OK")
    assert ledger.verify_chain_integrity() is True
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

