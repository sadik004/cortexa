"""Locked 5-Gate Verification Suite for TAB 76: Production Docker Compose & Healthcheck Orchestrator."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.infra.stack_manifest import ProductionStackOrchestrator


def test_gate_a_functional_happy_path() -> None:
    orch = ProductionStackOrchestrator()
    spec = orch.build_compose_dict(worker_replicas=4, api_port=8080)
    res = orch.validate_stack(spec)
    assert res["valid"] is True
    assert res["service_count"] == 5
    assert spec["services"]["cortexa-worker"]["shm_size"] == "2gb"


def test_gate_b_edge_case_and_adversarial() -> None:
    orch = ProductionStackOrchestrator()
    bad_spec = {"services": {"cortexa-worker": {"shm_size": "64mb", "depends_on": ["nonexistent"]}}}
    res = orch.validate_stack(bad_spec)
    assert res["valid"] is False
    assert "worker_missing_2gb_shm_size" in res["errors"]
    assert "broken_dependency:cortexa-worker->nonexistent" in res["errors"]


def test_gate_c_sota_mathematical_invariant() -> None:
    orch = ProductionStackOrchestrator()
    spec = orch.build_compose_dict(worker_replicas=3)
    assert spec["services"]["cortexa-worker"]["deploy"]["replicas"] == 3
    for stateful in ("postgres", "redis", "rabbitmq"):
        assert "healthcheck" in spec["services"][stateful]


def test_gate_d_latency_and_memory_leak_guard() -> None:
    orch = ProductionStackOrchestrator()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(400):
        s = orch.build_compose_dict()
        orch.validate_stack(s)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

