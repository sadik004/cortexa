"""Locked 5-Gate Verification Suite for TAB 85: FastAPI/OpenAPI 3.1.0 SaaS Gateway & Final Verifier."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.gateways.api_server import CortexaSaaSGateway


def test_gate_a_functional_happy_path() -> None:
    gw = CortexaSaaSGateway(api_keys={"pro_key": 10})
    r_health = gw.handle_request("GET", "/healthz")
    assert r_health["status"] == 200

    r_hunt = gw.handle_request(
        "POST",
        "/v1/hunt-clients",
        headers={"X-API-Key": "pro_key"},
        body={
            "job_text": "Need Cloudflare bypass on https://leads.io for HubSpot $600",
            "sample": [{"company": "A", "email": "a@leads.io"}, {"company": "B", "email": "b@leads.io"}],
            "visible_rows": 1,
        },
    )
    assert r_hunt["status"] == 200
    assert r_hunt["remaining_credits"] == 9
    assert r_hunt["body"]["target_url"] == "https://leads.io"


def test_gate_b_edge_case_and_adversarial() -> None:
    gw = CortexaSaaSGateway(api_keys={"empty_key": 0})
    r_401 = gw.handle_request("POST", "/v1/scrape", headers={"X-API-Key": "wrong"})
    assert r_401["status"] == 401
    r_429 = gw.handle_request("POST", "/v1/scrape", headers={"X-API-Key": "empty_key"})
    assert r_429["status"] == 429


def test_gate_c_sota_mathematical_invariant() -> None:
    gw = CortexaSaaSGateway()
    oas = gw.handle_request("GET", "/openapi.json")["body"]
    assert oas["openapi"] == "3.1.0"
    assert "/v1/scrape" in oas["paths"] and "/v1/hunt-clients" in oas["paths"]


def test_gate_d_latency_and_memory_leak_guard() -> None:
    gw = CortexaSaaSGateway(api_keys={"k": 1000})
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(300):
        gw.handle_request("POST", "/v1/scrape", headers={"X-API-Key": "k"}, body={"url": "https://a.io", "html": "<h1>Hi</h1>"})
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

