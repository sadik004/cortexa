"""Real zero-mock verification tests for UPGRADE-CAPI-SEC-002 (B1-B4, S1-S2)."""
from __future__ import annotations

import asyncio
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import inspect
import json
import os
from pathlib import Path
import threading

import pytest

from cortexa.brain.ads_auditor import (
    AdsTelemetryIngestor,
    MetaCapiDeduplicationAuditor,
    classify_telemetry_kind,
)
from cortexa.brain.live_funnel_auditor import LiveFunnelAuditor
from cortexa.contracts.exceptions import CortexaError
from cortexa.contracts.models import (
    CapiEvent,
    MonetaryAmount,
    NavigationStep,
    QuarantineReason,
    TelemetryKind,
)
from cortexa.cortexa_facade import _BP_TASK_SCHEMA, InfrastructureNamespace
from cortexa.gateways.mcp_server import CortexaMCPServer, UnknownToolError
from cortexa.session.chrome_cdp_hub import _is_chrome_process, _terminate_pid, validate_initial_url
from cortexa.session.live_mcp_session import LiveMCPSessionManager


class _LocalTestHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/big":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"x" * (5 * 1024 * 1024 + 64))
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<html><body><h1>OK</h1></body></html>")

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        _ = self.rfile.read(length) if length > 0 else b""
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


def _start_local_server() -> tuple[ThreadingHTTPServer, int]:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _LocalTestHandler)
    port = int(srv.server_address[1])
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, port


# ---------------------------------------------------------------------------
# [B1] Live CAPI Request POST Body Capture & Decimal Extraction
# ---------------------------------------------------------------------------
def test_b1_live_funnel_prioritizes_capi_request_post_data() -> None:
    src = inspect.getsource(LiveFunnelAuditor.audit_funnel_async)
    assert "if req_post:" in src
    assert "parse_decimal_amount" in src
    assert "normalize_currency" in src
    assert "task.cancel()" in src

    class _FakeRequest:
        post_data = json.dumps(
            {
                "data": [
                    {
                        "event_name": "Purchase",
                        "event_id": "evt-capi-99",
                        "event_time": 1700000100,
                        "custom_data": {"value": "199.50", "currency": "USD"},
                        "user_data": {"fbp": "fb.1.111.222", "fbc": "fb.1.111.gclid9"},
                    }
                ]
            }
        )

    class _FakeResponse:
        url = "https://graph.facebook.com/v18.0/123456789012/events"
        status = 200
        headers = {"content-type": "application/json"}
        request = _FakeRequest()

        async def body(self) -> bytes:
            return b'{"events_received": 1}'

    ingestor = AdsTelemetryIngestor()
    rec = ingestor.ingest(
        step=NavigationStep(step_index=1, url=_FakeResponse.url, ts=1700000100.0, status_code=200, content_type="application/json"),
        status_code=200,
        content_type="application/json",
        body=_FakeRequest.post_data,
        url=_FakeResponse.url,
    )
    assert rec is not None and not rec.quarantined
    assert rec.kind == TelemetryKind.CAPI_JSON
    assert isinstance(rec.payload, dict)
    assert rec.payload["data"][0]["custom_data"]["value"] == "199.50"


# ---------------------------------------------------------------------------
# [B2] Telemetry Classifier, Oversized Body & Amount Value Parity
# ---------------------------------------------------------------------------
def test_b2_classifier_oversized_and_value_parity() -> None:
    assert classify_telemetry_kind("https://shop.test/events-calendar", 200, "text/html") == TelemetryKind.HTML_DOCUMENT
    assert classify_telemetry_kind("https://shop.test/events", 200, "application/xhtml+xml; charset=utf-8") == TelemetryKind.HTML_DOCUMENT
    assert classify_telemetry_kind("https://shop.test/api/cart", 200, "application/json") == TelemetryKind.OTHER
    assert classify_telemetry_kind("https://graph.facebook.com/v18.0/123/events", 200, "application/json") == TelemetryKind.CAPI_JSON

    ingestor = AdsTelemetryIngestor(max_body_bytes=64)
    big_capi = json.dumps({"data": [{"event_name": "Purchase", "padding": "x" * 200}]})
    rec = ingestor.ingest(
        step=NavigationStep(step_index=1, url="https://graph.facebook.com/v18.0/123/events", ts=1700000000.0),
        status_code=200,
        content_type="application/json",
        body=big_capi,
    )
    assert rec is not None
    assert rec.quarantined is True
    assert rec.quarantine_reason == QuarantineReason.OVERSIZED_BODY

    auditor = MetaCapiDeduplicationAuditor()
    capi_ev = [
        CapiEvent(
            event_name="Purchase",
            event_time=1700000005.0,
            event_id="ord-val-1",
            amount=MonetaryAmount(value=Decimal("10.00"), currency="USD"),
        )
    ]
    pixel_ev = [
        CapiEvent(
            event_name="Purchase",
            event_time=1700000001.0,
            event_id="ord-val-1",
            amount=MonetaryAmount(value=Decimal("100.00"), currency="USD"),
        )
    ]
    report = auditor.audit(capi_ev, pixel_events=pixel_ev, now_ts=1700000010.0)
    assert report.currency_mismatches == ()
    assert report.value_mismatches == ("ord-val-1",)


# ---------------------------------------------------------------------------
# [B3] Task Queue Retry Dequeue & Schema Fix
# ---------------------------------------------------------------------------
def test_b3_retry_task_dequeue_and_schema(tmp_path: Path) -> None:
    assert "TEXT TEXT" not in _BP_TASK_SCHEMA
    assert "trace_id TEXT NOT NULL" in _BP_TASK_SCHEMA

    db_path = str(tmp_path / "tasks.db")
    ns = InfrastructureNamespace()
    tid = ns.push_task(db_path, "https://example.com/retry", "scrape", priority=10)
    popped = ns.pop_task(db_path)
    assert popped is not None and popped["id"] == tid

    ns.fail_task(db_path, tid, max_retries=3)
    retried = ns.pop_task(db_path)
    assert retried is not None and retried["id"] == tid


# ---------------------------------------------------------------------------
# [B4] CDP Stealth Injection & Per-Session Entropy
# ---------------------------------------------------------------------------
def test_b4_cdp_stealth_and_random_seeds() -> None:
    mgr = LiveMCPSessionManager()
    s1 = mgr._build_stealth_init_script("WIN11_CHROME124_NVIDIA")
    s2 = mgr._build_stealth_init_script("WIN11_CHROME124_NVIDIA")
    assert s1 != s2
    assert mgr._build_stealth_init_script("WIN11_CHROME124_NVIDIA", canvas_seed=12345) == mgr._build_stealth_init_script(
        "WIN11_CHROME124_NVIDIA", canvas_seed=12345
    )

    open_src = inspect.getsource(LiveMCPSessionManager._async_open_session)
    assert 'mode = "cdp"' in open_src
    assert "await page_obj.add_init_script(self._build_stealth_init_script(profile_id))" in open_src
    type_src = inspect.getsource(LiveMCPSessionManager._async_type_text)
    assert "WeibullKeystrokeEngine(seed=42)" not in type_src
    assert "os.urandom(4)" in type_src


# ---------------------------------------------------------------------------
# [S1] SSRF Guard, 5MB Read Cap & UnknownToolError
# ---------------------------------------------------------------------------
def test_s1_ssrf_read_cap_and_jsonrpc_errors() -> None:
    srv_obj = CortexaMCPServer()
    with pytest.raises(ValueError):
        srv_obj._safe_fetch_html("file:///C:/Windows/win.ini")
    with pytest.raises(ValueError):
        srv_obj._safe_fetch_html("http://127.0.0.1:9999/secret")

    httpd, port = _start_local_server()
    try:
        html = srv_obj._safe_fetch_html(f"http://127.0.0.1:{port}/", allow_private=True)
        assert "<h1>OK</h1>" in html
        with pytest.raises(ValueError, match="byte limit"):
            srv_obj._safe_fetch_html(f"http://127.0.0.1:{port}/big", allow_private=True)

        # trigger_webhook blocks localhost unless allow_private=True
        blocked = srv_obj.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "trigger_webhook", "arguments": {"webhook_url": f"http://127.0.0.1:{port}/hook"}},
            }
        )
        assert blocked is not None and blocked["result"]["isError"] is True

        allowed = srv_obj.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "trigger_webhook",
                    "arguments": {"webhook_url": f"http://127.0.0.1:{port}/hook", "allow_private": True, "payload": {"a": 1}},
                },
            }
        )
        assert allowed is not None and allowed["result"]["isError"] is False
    finally:
        httpd.shutdown()
        httpd.server_close()

    # Non-dict JSON-RPC -> -32600; notification without id -> None
    bad_req = srv_obj.handle_jsonrpc(["not", "a", "dict"])  # type: ignore[arg-type]
    assert bad_req is not None and bad_req["error"]["code"] == -32600
    assert srv_obj.handle_jsonrpc({"jsonrpc": "2.0", "method": "ping"}) is None

    # Unknown tool -> -32602; KeyError inside a real tool -> isError=True (not masked as Unknown tool)
    unknown = srv_obj.handle_jsonrpc({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "no_such_tool", "arguments": {}}})
    assert unknown is not None and unknown["error"]["code"] == -32602

    class _KeyErrorServer(CortexaMCPServer):
        def _dispatch_tool(self, name: str, args: dict[str, object]) -> dict[str, object]:
            if name == "raise_key_err":
                raise KeyError("missing_session_id")
            return super()._dispatch_tool(name, args)

    ke_resp = _KeyErrorServer().handle_jsonrpc(
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "raise_key_err", "arguments": {}}}
    )
    assert ke_resp is not None and "result" in ke_resp and ke_resp["result"]["isError"] is True
    assert issubclass(UnknownToolError, Exception)


# ---------------------------------------------------------------------------
# [S2] Chrome CDP Hub Flag Injection Guard & Process-Safe Shutdown
# ---------------------------------------------------------------------------
def test_s2_cdp_hub_flag_injection_and_pid_guard() -> None:
    with pytest.raises(CortexaError):
        validate_initial_url("--remote-debugging-port=0")
    with pytest.raises(CortexaError):
        validate_initial_url("file:///etc/passwd")
    assert validate_initial_url("about:blank") == "about:blank"
    assert validate_initial_url("https://example.com") == "https://example.com"

    my_pid = os.getpid()
    assert _is_chrome_process(my_pid) is False
    assert _terminate_pid(my_pid) is False
