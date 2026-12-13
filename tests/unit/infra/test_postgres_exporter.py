"""Locked 5-Gate Verification Suite for TAB 69: PostgreSQL JSONB GIN & Idempotent Upsert Exporter."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.infra.postgres_exporter import PostgresJSONBExporter


def test_gate_a_functional_happy_path() -> None:
    exp = PostgresJSONBExporter("sqlite:///:memory:", table_name="agency_leads")
    n = exp.upsert_records(
        [
            {"id": "A1", "url": "https://a.io", "platform": "HubSpot", "budget": 5000},
            {"id": "A2", "url": "https://b.io", "platform": "GoHighLevel", "budget": 3000},
        ]
    )
    assert n == 2
    hits = exp.query_containment({"platform": "HubSpot"})
    assert len(hits) == 1 and hits[0]["id"] == "A1"
    exp.close()


def test_gate_b_edge_case_and_adversarial() -> None:
    exp = PostgresJSONBExporter("sqlite:///:memory:", table_name="drop;table--")
    assert exp.table_name == "droptable"
    exp.upsert_records([{"id": "K1", "val": 1}, {"id": "K1", "val": 2}])
    rows = exp.query_containment()
    assert len(rows) == 1 and rows[0]["val"] == 2
    exp.close()


def test_gate_c_sota_mathematical_invariant() -> None:
    exp = PostgresJSONBExporter("sqlite:///:memory:", table_name="cortexa_docs")
    ddl = exp.get_postgres_ddl()
    assert "JSONB NOT NULL" in ddl
    assert "USING GIN (payload jsonb_path_ops)" in ddl
    exp.close()


def test_gate_d_latency_and_memory_leak_guard() -> None:
    exp = PostgresJSONBExporter("sqlite:///:memory:")
    tracemalloc.start()
    t0 = time.perf_counter()
    exp.upsert_records([{"id": f"id_{i}", "score": i} for i in range(300)])
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    exp.close()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

