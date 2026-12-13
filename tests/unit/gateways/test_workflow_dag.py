"""Locked 5-Gate Verification Suite for TAB 79: Deterministic DAG Workflow Orchestrator."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.gateways.workflow_dag import DeterministicWorkflowOrchestrator, WorkflowStepSpec


def test_gate_a_functional_happy_path() -> None:
    orch = DeterministicWorkflowOrchestrator()
    steps = [
        WorkflowStepSpec("s1", "AUTH", params={"session_token": "tok_99"}),
        WorkflowStepSpec("s2", "SCRAPE", params={"url": "https://a.io"}, required_context_keys=["session_token"]),
    ]
    res = orch.execute_workflow("wf_1", steps)
    assert res.status == "COMPLETED"
    assert len(res.provenance_chain) == 2
    assert len(res.provenance_hash) == 64


def test_gate_b_edge_case_and_adversarial() -> None:
    orch = DeterministicWorkflowOrchestrator()
    steps = [
        WorkflowStepSpec("s1", "SCRAPE", required_context_keys=["missing_token"]),
    ]
    res = orch.execute_workflow("wf_fail", steps)
    assert res.status == "FAILED"
    assert res.failed_step_id == "s1"
    assert res.error == "missing_precondition:missing_token"


def test_gate_c_sota_mathematical_invariant() -> None:
    orch = DeterministicWorkflowOrchestrator()
    steps = [WorkflowStepSpec("s1", "A", params={"x": 1})]
    r1 = orch.execute_workflow("wf", steps)
    r2 = orch.execute_workflow("wf", steps)
    assert r1.provenance_hash == r2.provenance_hash


def test_gate_d_latency_and_memory_leak_guard() -> None:
    orch = DeterministicWorkflowOrchestrator()
    steps = [WorkflowStepSpec("s1", "A", params={"k": "v"}), WorkflowStepSpec("s2", "B", required_context_keys=["k"])]
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(300):
        orch.execute_workflow("wf", steps)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

