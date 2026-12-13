"""Locked 5-Gate Verification Suite for TAB 49: Tier-0 Passive XHR & GraphQL Sniffer."""
from pathlib import Path
import time
import tracemalloc


from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.distill.xhr_sniffer import PassiveXHRAndGraphQLSniffer




GQL_SAMPLE = {
    "data": {
        "search": {
            "edges": [
                {"node": {"sku": "A1", "title": "Widget 1"}},
                {"node": {"sku": "A2", "title": "Widget 2"}},
            ],
            "pageInfo": {"hasNextPage": True, "endCursor": "cursor_xyz"},
        }
    }
}




def test_gate_a_functional_happy_path() -> None:
    sniffer = PassiveXHRAndGraphQLSniffer()
    rec = sniffer.record_payload("https://api.example.com/graphql", 200, GQL_SAMPLE)
    assert rec is not None
    assert len(rec.extracted_records) == 2
    assert rec.extracted_records[0]["sku"] == "A1"
    assert rec.has_next_page is True
    assert rec.end_cursor == "cursor_xyz"




def test_gate_b_edge_case_and_adversarial() -> None:
    sniffer = PassiveXHRAndGraphQLSniffer()
    assert sniffer.record_payload("https://api.example.com/err", 500, GQL_SAMPLE) is None
    assert sniffer.record_payload("https://api.example.com/bad", 200, "{not_valid_json") is None
    assert sniffer.filter_endpoints(["/graphql"]) == []




def test_gate_c_sota_mathematical_invariant() -> None:
    sniffer = PassiveXHRAndGraphQLSniffer()
    rest_json = '{"items": [{"id": 10}], "next_cursor": "nxt_2", "has_more": true}'
    entry = sniffer.record_payload("https://api.example.com/v1/items", 200, rest_json)
    assert entry is not None
    assert entry.extracted_records == [{"id": 10}]
    assert entry.has_next_page is True and entry.end_cursor == "nxt_2"




def test_gate_d_latency_and_memory_leak_guard() -> None:
    sniffer = PassiveXHRAndGraphQLSniffer()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(400):
        PassiveXHRAndGraphQLSniffer.extract_record_items(GQL_SAMPLE)
        PassiveXHRAndGraphQLSniffer.extract_relay_pagination(GQL_SAMPLE)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576




def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
