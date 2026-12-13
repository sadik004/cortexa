"""Locked 5-Gate Verification Suite for TAB 109: W3C IndexedDB, localStorage & sessionStorage Harvester."""

from __future__ import annotations

from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.extraction.indexeddb_storage_dump import (
    BrowserStorageDump,
    IndexedDBStorageHarvester,
)


def test_indexeddb_and_localstorage_extraction_and_hydration() -> None:
    """Verbatim Section 7 canonical test function."""
    harvester = IndexedDBStorageHarvester()
    dump = BrowserStorageDump(
        origin="https://app.example.com",
        local_storage={"apollo-cache": '[{"id":"item_1","price":49.99}]'},
        session_storage={"tab_id": "t_1"},
        indexeddb_stores={"firebaseLocalStorageDb.firebaseLocalStorage": [{"uid": "u_99", "token": "jwt_xyz"}]},
    )
    recs = harvester.extract_embedded_json_records(dump)
    assert len(recs) == 2
    assert recs[0]["uid"] == "u_99"
    assert recs[1]["id"] == "item_1"

    js = harvester.build_hydration_js(dump)
    assert "localStorage.setItem" in js
    assert "apollo-cache" in js
    assert "indexedDB.databases" in harvester.build_extraction_js()


def test_gate_a_section_7_canonical_verification() -> None:
    harvester = IndexedDBStorageHarvester()
    dump = BrowserStorageDump(
        origin="https://app.example.com",
        local_storage={"apollo-cache": '[{"id":"item_1","price":49.99}]'},
        session_storage={"tab_id": "t_1"},
        indexeddb_stores={"firebaseLocalStorageDb.firebaseLocalStorage": [{"uid": "u_99", "token": "jwt_xyz"}]},
    )
    recs = harvester.extract_embedded_json_records(dump)
    assert len(recs) == 2
    assert recs[0]["uid"] == "u_99"
    assert recs[1]["id"] == "item_1"
    js = harvester.build_hydration_js(dump)
    assert "localStorage.setItem" in js
    assert "indexedDB.databases" in harvester.build_extraction_js()


def test_gate_b_empty_corrupted_and_immutability_contracts() -> None:
    harvester = IndexedDBStorageHarvester()
    bad_dump = BrowserStorageDump(
        origin="https://app.example.com",
        local_storage={"corrupt": "{not_valid_json", "scalar": '"just_string"'},
        indexeddb_stores={"store.items": [{"valid": True}]},
    )
    recs = harvester.extract_embedded_json_records(bad_dump)
    assert recs == [{"valid": True}]


def test_gate_c_sota_deterministic_key_sorting() -> None:
    harvester = IndexedDBStorageHarvester()
    dump = BrowserStorageDump(
        origin="https://app.example.com",
        local_storage={"b_key": '{"v": 2}', "a_key": '{"v": 1}'},
    )
    recs = harvester.extract_embedded_json_records(dump)
    assert [r["_source_key"] for r in recs] == ["a_key", "b_key"]


def test_gate_d_high_throughput_storage_dump_latency() -> None:
    harvester = IndexedDBStorageHarvester()
    dump = BrowserStorageDump(
        origin="https://app.example.com",
        local_storage={"cache": '[{"id": 1}, {"id": 2}]'},
    )
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(400):
        _ = harvester.extract_embedded_json_records(dump)
        _ = harvester.build_hydration_js(dump)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
