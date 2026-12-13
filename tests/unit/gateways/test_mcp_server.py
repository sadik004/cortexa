"""Locked 5-Gate Verification Suite for TAB 82: Anthropic MCP JSON-RPC 2.0 Server."""
import json
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.gateways.mcp_server import CortexaMCPServer


def test_gate_a_functional_happy_path() -> None:
    srv = CortexaMCPServer()
    init_resp = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_resp["result"]["serverInfo"]["name"] == "cortexa-mcp"

    tools_resp = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert len(tools_resp["result"]["tools"]) >= 2


def test_gate_b_edge_case_and_adversarial() -> None:
    srv = CortexaMCPServer()
    err_m = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 3, "method": "nonexistent/method"})
    assert err_m["error"]["code"] == -32601

    err_t = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "bad_tool"}})
    assert err_t["error"]["code"] == -32602


def test_gate_c_sota_mathematical_invariant() -> None:
    srv = CortexaMCPServer()
    call_resp = srv.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "cortexa_build_client_preview",
                "arguments": {
                    "records": [{"company": "A", "email": "a@a.io"}, {"company": "B", "email": "b@b.io"}],
                    "visible_rows": 1,
                },
            },
        }
    )
    assert call_resp["result"]["isError"] is False
    parsed = json.loads(call_resp["result"]["content"][0]["text"])
    assert parsed[0]["_preview_locked"] is False and parsed[1]["_preview_locked"] is True


def test_gate_d_latency_and_memory_leak_guard() -> None:
    srv = CortexaMCPServer()
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(300):
        srv.handle_jsonrpc({"jsonrpc": "2.0", "id": i, "method": "ping"})
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

