"""Locked 5-Gate Verification Suite for TAB 44: CDP Shadow DOM & Iframe Tree Inspector."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.session.shadow_piercer import CDPShadowAndIframePiercer

SAMPLE_CDP_TREE = {
    "nodeType": 9,
    "localName": "document",
    "children": [
        {
            "nodeType": 1,
            "localName": "div",
            "backendNodeId": 10,
            "attributes": ["id", "widget-wrapper"],
            "shadowRoots": [
                {
                    "nodeType": 11,
                    "shadowRootType": "closed",
                    "children": [
                        {
                            "nodeType": 1,
                            "localName": "iframe",
                            "backendNodeId": 20,
                            "contentDocument": {
                                "nodeType": 9,
                                "localName": "document",
                                "children": [
                                    {
                                        "nodeType": 1,
                                        "localName": "button",
                                        "backendNodeId": 99,
                                        "attributes": ["data-action", "continue"],
                                        "children": [{"nodeType": 3, "nodeValue": "Continue to Dashboard"}],
                                    }
                                ],
                            },
                        }
                    ],
                }
            ],
        }
    ],
}


def test_gate_a_functional_happy_path() -> None:
    piercer = CDPShadowAndIframePiercer()
    cmd = piercer.build_cdp_describe_command()
    assert cmd == {"method": "DOM.describeNode", "params": {"depth": -1, "pierce": True}}
    hits = piercer.query_pierced_nodes(SAMPLE_CDP_TREE, tag="button", text_contains="continue to dashboard")
    assert len(hits) == 1
    assert hits[0].backend_node_id == 99
    assert hits[0].in_shadow_root is True
    assert hits[0].shadow_mode == "closed"
    assert hits[0].in_iframe is True


def test_gate_b_edge_case_and_adversarial() -> None:
    piercer = CDPShadowAndIframePiercer()
    assert piercer.flatten_cdp_tree({}) == []
    assert piercer.query_pierced_nodes(SAMPLE_CDP_TREE, tag="nonexistent") == []


def test_gate_c_sota_mathematical_invariant() -> None:
    piercer = CDPShadowAndIframePiercer()
    nodes = piercer.flatten_cdp_tree(SAMPLE_CDP_TREE)
    assert [n.backend_node_id for n in nodes] == [10, 20, 99]
    assert "::shadow(closed)" in nodes[-1].composed_path
    assert "::iframe" in nodes[-1].composed_path


def test_gate_d_latency_and_memory_leak_guard() -> None:
    piercer = CDPShadowAndIframePiercer()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(400):
        piercer.query_pierced_nodes(SAMPLE_CDP_TREE, tag="button")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

