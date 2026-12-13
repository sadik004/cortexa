"""Locked 5-Gate Verification Suite for TAB 41: Browser-to-HTTP Clearance Promotion Bridge."""
import asyncio
from pathlib import Path
import time
import tracemalloc
from typing import Any, Dict, Optional

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.transport.clearance_bridge import BrowserClearanceBridge, ClearanceLease


def test_gate_a_functional_happy_path() -> None:
    bridge = BrowserClearanceBridge()

    async def fake_http(url: str, headers: Dict[str, str], proxy: Optional[str]) -> Dict[str, Any]:
        if "cf_clearance=valid_tok" in headers.get("Cookie", "") and proxy == "http://sticky:8080":
            return {"status": 200, "headers": {}, "body": "REAL_DATA_OK", "url": url}
        return {"status": 403, "headers": {"cf-mitigated": "challenge"}, "body": "Just a moment...", "url": url}

    async def fake_solver(url: str) -> ClearanceLease:
        return ClearanceLease(
            domain="protected.io",
            cookies={"cf_clearance": "valid_tok"},
            headers={"User-Agent": "Chrome/124"},
            proxy_url="http://sticky:8080",
        )

    r1 = asyncio.run(bridge.fetch_with_promotion("https://protected.io/p1", fake_http, fake_solver))
    r2 = asyncio.run(bridge.fetch_with_promotion("https://protected.io/p2", fake_http, fake_solver))
    assert r1["body"] == "REAL_DATA_OK"
    assert r1["execution_tier"] == "HTTP_PROMOTED_AFTER_BROWSER_SOLVE"
    assert r2["execution_tier"] == "HTTP_WITH_PROMOTED_CLEARANCE"
    assert bridge.stats["challenge_escalations"] == 1
    assert bridge.stats["promoted_http_reuses"] == 2


def test_gate_b_edge_case_and_adversarial() -> None:
    bridge = BrowserClearanceBridge()
    expired = ClearanceLease(domain="old.io", cookies={"a": "1"}, acquired_at=10.0, ttl_seconds=30.0)
    bridge.store_lease(expired)
    assert bridge.get_valid_lease("https://old.io/x", now=50.0) is None


def test_gate_c_sota_mathematical_invariant() -> None:
    bridge = BrowserClearanceBridge()
    assert bridge.is_challenge_response(503, {}, "<html>Attention Required! | Cloudflare</html>") is True
    assert bridge.is_challenge_response(200, {"x-datadome": "protected"}, "ok") is True
    assert bridge.is_challenge_response(200, {}, "normal page content") is False


def test_gate_d_latency_and_memory_leak_guard() -> None:
    bridge = BrowserClearanceBridge()
    bridge.store_lease(ClearanceLease(domain="fast.io", cookies={"cf_clearance": "ok"}))
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        lease = bridge.get_valid_lease("https://fast.io/item")
        assert lease is not None
        lease.build_request_headers({"Accept": "application/json"})
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

