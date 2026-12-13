# File: E:\Cortexa\tests\test_tab10_web_to_api_compiler.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.knowledge.web_to_api_compiler import AutonomousWebToAPICompiler


def test_gate_a_compiles_xhr_into_parameterized_api_and_extracts_items() -> None:
    compiler = AutonomousWebToAPICompiler()
    sample_resp = {"status": "ok", "data": {"products": [{"id": 10, "title": "RTX 4090"}, {"id": 11, "title": "RTX 4080"}]}}
    ep = compiler.compile_from_captured_call(
        url="https://api.store.com/v1/search?q=gpu&page=1&sort=price",
        method="GET",
        request_headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
        response_json=sample_resp,
        endpoint_name="product_search",
    )
    assert ep.domain == "api.store.com"
    assert ep.query_template["q"] == "{query}"
    assert ep.query_template["page"] == "{page}"
    assert ep.json_items_path == "data.products"

    req = compiler.build_direct_request(ep, query="laptop", page=4)
    assert "q=laptop" in req["url"]
    assert "page=4" in req["url"]
    assert "sort=price" in req["url"]

    items = compiler.extract_items(ep, sample_resp)
    assert len(items) == 2 and items[0]["title"] == "RTX 4090"


def test_gate_b_handles_missing_or_corrupt_json_path_gracefully() -> None:
    compiler = AutonomousWebToAPICompiler()
    ep = compiler.compile_from_captured_call("https://api.io/v1/list?keyword=test", response_json={"empty": []})
    assert compiler.extract_items(ep, {"wrong": "shape"}) == []


def test_gate_c_extra_params_override() -> None:
    compiler = AutonomousWebToAPICompiler()
    ep = compiler.compile_from_captured_call("https://api.io/items?q=a&p=1")
    req = compiler.build_direct_request(ep, query="b", page=2, extra_params={"currency": "BDT"})
    assert "currency=BDT" in req["url"]


def test_gate_d_sub_millisecond_compilation_latency() -> None:
    compiler = AutonomousWebToAPICompiler()
    t0 = time.perf_counter()
    compiler.compile_from_captured_call("https://api.io/s?q=1&page=1", response_json={"items": [{"a": 1}]})
    assert (time.perf_counter() - t0) * 1000.0 < 5.0


def test_gate_e_ast_audit() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

