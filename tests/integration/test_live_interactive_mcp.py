"""Integration verification suite for Live Interactive Chrome/Playwright MCP & Streamable HTTP Transport.

Validates:
1. Live Interactive Chrome/Playwright session lifecycle (open, snapshot, type, click, screenshot, close).
2. Interactive indexed element ref_id resolution and DOM distillation.
3. Sensitive action safety guardrail (warning without confirm_sensitive, execution with confirm_sensitive).
4. Streamable HTTP POST /mcp endpoint on CortexaSaaSGateway with authentication and quota enforcement.
5. Strict backward compatibility for existing stateless MCP tool calls.
"""
from __future__ import annotations

import asyncio
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import secrets
import socketserver
import threading
import time
from typing import Any, Dict, List, Optional
import urllib.parse

import pytest

from cortexa.gateways.api_server import CortexaSaaSGateway
from cortexa.gateways.mcp_server import CortexaMCPServer


class _InteractiveTestServerHandler(BaseHTTPRequestHandler):
    submitted_payloads: List[Dict[str, str]] = []
    actions_log: List[str] = []

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/app":
            html = (
                "<!DOCTYPE html>"
                "<html>"
                "<head><title>Cortexa Interactive Test App</title></head>"
                "<body>"
                "  <h1>User Management Dashboard</h1>"
                "  <form id='user-form' onsubmit='event.preventDefault(); document.getElementById(\"result-box\").innerText = \"SAVED:\" + document.getElementById(\"user-input\").value;'>"
                "    <label for='user-input'>Username:</label>"
                "    <input type='text' id='user-input' name='username' placeholder='Enter username' />"
                "    <label for='email-input'>Email:</label>"
                "    <input type='email' id='email-input' name='email' placeholder='Enter email' />"
                "    <button type='submit' id='submit-btn'>Submit Profile</button>"
                "  </form>"
                "  <hr/>"
                "  <div class='danger-zone'>"
                "    <button type='button' id='delete-btn' onclick='document.getElementById(\"result-box\").innerText = \"ACCOUNT_DELETED\";'>Delete Account</button>"
                "  </div>"
                "  <div id='result-box'>WAITING</div>"
                "</body>"
                "</html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            _InteractiveTestServerHandler.actions_log.append("GET /app")
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        _InteractiveTestServerHandler.submitted_payloads.append({"path": self.path, "body": raw})
        resp = b'{"status":"ok"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(resp)))
        self.end_headers()
        self.wfile.write(resp)

    def log_message(self, format: str, *args: Any) -> None:
        return


class _ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True


@pytest.fixture(scope="module")
def interactive_server():
    _InteractiveTestServerHandler.submitted_payloads.clear()
    _InteractiveTestServerHandler.actions_log.clear()
    server = _ThreadedTCPServer(("127.0.0.1", 0), _InteractiveTestServerHandler)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    yield port
    server.shutdown()
    server.server_close()


def test_live_interactive_mcp_session_flow(interactive_server: int, tmp_path: Path) -> None:
    port = interactive_server
    srv = CortexaMCPServer()
    srv.live_sessions.screenshot_dir = tmp_path.resolve()
    sid = f"sess_{secrets.token_hex(4)}"

    try:
        # 1. Open live persistent session in headless mode
        open_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {
                        "url": f"http://127.0.0.1:{port}/app",
                        "live": True,
                        "session_id": sid,
                        "headless": True,
                    },
                },
            }
        )
        assert "error" not in open_resp
        assert open_resp["result"]["isError"] is False
        open_data = json.loads(open_resp["result"]["content"][0]["text"])
        assert open_data["session_id"] == sid
        assert open_data["mode"] in ("cdp", "persistent")
        assert "Cortexa Interactive Test App" in open_data["title"]

        # 2. Get snapshot with indexed interactive elements
        snap_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "stealth_get_snapshot",
                    "arguments": {"session_id": sid, "include_elements": True},
                },
            }
        )
        assert "error" not in snap_resp
        assert snap_resp["result"]["isError"] is False
        snap_data = json.loads(snap_resp["result"]["content"][0]["text"])
        elements = snap_data["elements"]
        assert len(elements) >= 3
        assert "indexed_summary" in snap_data
        assert "User Management Dashboard" in snap_data["markdown"]

        # Identify ref_ids for username input, submit button, and delete button
        user_input_ref = next(
            (el["ref_id"] for el in elements if el["name"] == "username" or "user-input" in el["selector"]),
            None,
        )
        submit_btn_ref = next(
            (el["ref_id"] for el in elements if "submit" in el["text"].lower() or "submit" in el["selector"].lower()),
            None,
        )
        delete_btn_ref = next(
            (el["ref_id"] for el in elements if "delete" in el["text"].lower() or "delete" in el["selector"].lower()),
            None,
        )
        assert user_input_ref is not None, "Failed locating username input in snapshot"
        assert submit_btn_ref is not None, "Failed locating submit button in snapshot"
        assert delete_btn_ref is not None, "Failed locating delete button in snapshot"

        # 3. Type username using ref_id
        type_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "stealth_type",
                    "arguments": {
                        "session_id": sid,
                        "ref_id": user_input_ref,
                        "text": "alice_test",
                        "clear_first": True,
                    },
                },
            }
        )
        assert "error" not in type_resp
        type_data = json.loads(type_resp["result"]["content"][0]["text"])
        assert type_data["status"] == "TYPED"
        assert type_data["text_length"] == len("alice_test")

        # 4. Click submit button using ref_id
        click_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "stealth_click",
                    "arguments": {
                        "session_id": sid,
                        "ref_id": submit_btn_ref,
                    },
                },
            }
        )
        assert "error" not in click_resp
        click_data = json.loads(click_resp["result"]["content"][0]["text"])
        assert click_data["status"] == "CLICKED"

        # 5. Snapshot confirms form submission occurred on the live page
        snap_after = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "stealth_get_snapshot",
                    "arguments": {"session_id": sid, "include_elements": True},
                },
            }
        )
        snap_after_data = json.loads(snap_after["result"]["content"][0]["text"])
        assert "SAVED:alice_test" in snap_after_data["markdown"]

        # 6. Capture screenshot and verify valid PNG header bytes
        shot_path = tmp_path / "test_screenshot.png"
        shot_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "take_screenshot",
                    "arguments": {
                        "session_id": sid,
                        "url": f"http://127.0.0.1:{port}/app",
                        "output_path": str(shot_path),
                    },
                },
            }
        )
        assert "error" not in shot_resp
        shot_data = json.loads(shot_resp["result"]["content"][0]["text"])
        assert shot_data["status"] == "CAPTURED"
        assert shot_path.exists()
        png_bytes = shot_path.read_bytes()
        assert png_bytes.startswith(b"\x89PNG\r\n\x1a\n")

        # 7. Sensitive Action Guardrail: Attempt clicking Delete Account without confirmation
        warn_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {
                    "name": "stealth_click",
                    "arguments": {
                        "session_id": sid,
                        "ref_id": delete_btn_ref,
                        "confirm_sensitive": False,
                    },
                },
            }
        )
        assert "error" not in warn_resp
        warn_data = json.loads(warn_resp["result"]["content"][0]["text"])
        assert warn_data["status"] == "WARNING_SENSITIVE_ACTION_REQUIRES_CONFIRMATION"

        # Now click Delete Account WITH confirm_sensitive=True
        exec_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 8,
                "method": "tools/call",
                "params": {
                    "name": "stealth_click",
                    "arguments": {
                        "session_id": sid,
                        "ref_id": delete_btn_ref,
                        "confirm_sensitive": True,
                    },
                },
            }
        )
        assert "error" not in exec_resp
        exec_data = json.loads(exec_resp["result"]["content"][0]["text"])
        assert exec_data["status"] == "CLICKED"

        # Verify page updated to ACCOUNT_DELETED
        snap_del = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 9,
                "method": "tools/call",
                "params": {
                    "name": "stealth_get_snapshot",
                    "arguments": {"session_id": sid, "include_elements": True},
                },
            }
        )
        snap_del_data = json.loads(snap_del["result"]["content"][0]["text"])
        assert "ACCOUNT_DELETED" in snap_del_data["markdown"]

        # 8. List and Close session
        list_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {"action": "list", "url": "https://localhost"},
                },
            }
        )
        list_data = json.loads(list_resp["result"]["content"][0]["text"])
        assert any(s["session_id"] == sid for s in list_data["sessions"])

        close_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {"action": "close", "session_id": sid, "url": "https://localhost"},
                },
            }
        )
        close_data = json.loads(close_resp["result"]["content"][0]["text"])
        assert close_data["status"] == "CLOSED"

    finally:
        srv.close()


def test_streamable_http_mcp_asgi_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORTEXA_MCP_PROFILE", "full")
    api_key = f"cortexa_key_{secrets.token_hex(6)}"
    gateway = CortexaSaaSGateway(api_keys={api_key: 100})

    async def _call_asgi(method: str, path: str, headers: Dict[str, str], body: Dict[str, Any]) -> tuple[int, Dict[str, Any]]:
        raw_body = json.dumps(body).encode("utf-8")
        scope = {
            "type": "http",
            "method": method,
            "path": path,
            "headers": [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()],
        }
        sent = False
        messages: List[Dict[str, Any]] = []

        async def _receive() -> Dict[str, Any]:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": raw_body, "more_body": False}
            return {"type": "http.disconnect"}

        async def _send(msg: Dict[str, Any]) -> None:
            messages.append(msg)

        await gateway(scope, _receive, _send)
        status = next(m["status"] for m in messages if m["type"] == "http.response.start")
        body_bytes = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
        parsed = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
        return status, parsed

    async def _test_flow() -> None:
        # 1. 401 Unauthorized when missing API key
        status_unauth, body_unauth = await _call_asgi(
            "POST",
            "/mcp",
            {"Content-Type": "application/json"},
            {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        assert status_unauth == 401
        assert body_unauth.get("error") == "invalid_or_missing_api_key"

        # 2. 200 OK on MCP initialize with X-API-Key
        status_init, body_init = await _call_asgi(
            "POST",
            "/mcp",
            {"Content-Type": "application/json", "X-API-Key": api_key},
            {"jsonrpc": "2.0", "id": 2, "method": "initialize"},
        )
        assert status_init == 200
        assert body_init["result"]["protocolVersion"] == "2026-07-28"
        assert body_init["result"]["serverInfo"]["name"] == "cortexa-mcp"

        # 3. 200 OK on tools/list (all 35 tools registered)
        status_list, body_list = await _call_asgi(
            "POST",
            "/mcp",
            {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
        )
        assert status_list == 200
        tools = body_list["result"]["tools"]
        assert len(tools) >= 39
        names = {t["name"] for t in tools}
        assert "stealth_open_page" in names
        assert "stealth_get_snapshot" in names
        assert "trigger_webhook" in names
        assert "audit_live_funnel" in names
        assert "consult_expert_council" in names
        assert "audit_campaign_roas" in names
        assert "audit_n8n_ghl_automation" in names

        # 4. tools/call execution via Bearer token decrements credit
        assert gateway.tenant_credits[api_key] == 100
        status_call, body_call = await _call_asgi(
            "POST",
            "/mcp",
            {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "cortexa_scrape_html",
                    "arguments": {
                        "url": "https://example.com/test",
                        "html": "<html><body><h1>Sample Title</h1><p>Sample content</p></body></html>",
                    },
                },
            },
        )
        assert status_call == 200
        assert "error" not in body_call
        assert gateway.tenant_credits[api_key] == 99

        # 5. OpenAPI schema includes /mcp path
        spec = gateway.get_openapi_31_schema()
        assert "/mcp" in spec["paths"]

    asyncio.run(_test_flow())


def test_stateless_backward_compatibility() -> None:
    srv = CortexaMCPServer()

    # 1. take_screenshot stateless return
    shot = srv.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "take_screenshot", "arguments": {"url": "https://example.com"}},
        }
    )
    assert "error" not in shot
    shot_res = json.loads(shot["result"]["content"][0]["text"])
    assert shot_res["status"] == "READY_FOR_CDP_CAPTURE"

    # 2. stealth_open_page stateless profile return
    prof = srv.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "stealth_open_page", "arguments": {"url": "https://example.com"}},
        }
    )
    assert "error" not in prof
    prof_res = json.loads(prof["result"]["content"][0]["text"])
    assert "profile" in prof_res

    # 3. stealth_click stateless bezier trajectory return
    clk = srv.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "stealth_click", "arguments": {"x": 200.0, "y": 150.0}},
        }
    )
    assert "error" not in clk
    clk_res = json.loads(clk["result"]["content"][0]["text"])
    assert "points" in clk_res and len(clk_res["points"]) >= 5

    # 4. stealth_type stateless keystroke events return
    typ = srv.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "stealth_type", "arguments": {"text": "hello"}},
        }
    )
    assert "error" not in typ
    typ_res = json.loads(typ["result"]["content"][0]["text"])
    assert "events" in typ_res and len(typ_res["events"]) >= 5


def test_screenshot_path_traversal_blocked(interactive_server: int, tmp_path: Path) -> None:
    port = interactive_server
    srv = CortexaMCPServer()
    allowed_dir = tmp_path / "shots"
    allowed_dir.mkdir(parents=True, exist_ok=True)
    srv.live_sessions.screenshot_dir = allowed_dir.resolve()
    sid = f"sess_path_{secrets.token_hex(4)}"

    try:
        open_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {
                        "url": f"http://127.0.0.1:{port}/app",
                        "live": True,
                        "session_id": sid,
                        "headless": True,
                        "user_data_dir": str(tmp_path / "prof"),
                    },
                },
            }
        )
        assert open_resp["result"]["isError"] is False

        # Attempt relative path traversal escape
        escape_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "take_screenshot",
                    "arguments": {
                        "session_id": sid,
                        "url": f"http://127.0.0.1:{port}/app",
                        "output_path": "../../escape.png",
                    },
                },
            }
        )
        assert escape_resp["result"]["isError"] is True
        assert not (tmp_path / "escape.png").exists()

        # Attempt invalid session_id with path traversal characters
        bad_sid_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {
                        "url": f"http://127.0.0.1:{port}/app",
                        "live": True,
                        "session_id": "../bad_sid",
                        "headless": True,
                    },
                },
            }
        )
        assert bad_sid_resp["result"]["isError"] is True
    finally:
        srv.close()


def test_ssrf_and_blocked_domains_enforced_on_open_and_navigate(
    interactive_server: int, tmp_path: Path
) -> None:
    port = interactive_server
    srv = CortexaMCPServer()
    sid = f"sess_ssrf_{secrets.token_hex(4)}"

    try:
        # 1. file:// local file disclosure must be rejected
        file_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {
                        "url": "file:///C:/Windows/win.ini",
                        "live": True,
                        "session_id": sid,
                        "headless": True,
                    },
                },
            }
        )
        assert file_resp["result"]["isError"] is True

        # 2. Non-localhost SSRF cdp_url must be rejected
        cdp_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {
                        "url": f"http://127.0.0.1:{port}/app",
                        "cdp_url": "http://169.254.169.254:9222",
                        "live": True,
                        "session_id": sid,
                        "headless": True,
                    },
                },
            }
        )
        assert cdp_resp["result"]["isError"] is True

        # 3. blocked_domains must be enforced immediately on stealth_open_page
        blk_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {
                        "url": f"http://127.0.0.1:{port}/app",
                        "blocked_domains": ["127.0.0.1"],
                        "live": True,
                        "session_id": sid,
                        "headless": True,
                        "user_data_dir": str(tmp_path / "prof_blk"),
                    },
                },
            }
        )
        assert blk_resp["result"]["isError"] is True
    finally:
        srv.close()


def test_coordinate_click_sensitive_guardrail_and_dry_run_no_mutation(
    interactive_server: int, tmp_path: Path
) -> None:
    port = interactive_server
    srv = CortexaMCPServer()
    sid = f"sess_guard_{secrets.token_hex(4)}"

    try:
        open_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {
                        "url": f"http://127.0.0.1:{port}/app",
                        "live": True,
                        "session_id": sid,
                        "headless": True,
                        "user_data_dir": str(tmp_path / "prof_guard"),
                    },
                },
            }
        )
        assert open_resp["result"]["isError"] is False

        snap_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "stealth_get_snapshot", "arguments": {"session_id": sid, "include_elements": True}},
            }
        )
        elements = json.loads(snap_resp["result"]["content"][0]["text"])["elements"]
        user_el = next(el for el in elements if el["name"] == "username")
        del_el = next(el for el in elements if "delete" in el["text"].lower())

        # Type initial value into username input
        srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "stealth_type",
                    "arguments": {
                        "session_id": sid,
                        "ref_id": user_el["ref_id"],
                        "text": "keep_me",
                    },
                },
            }
        )

        # Call dry_run=True with clear_first=True -> must NOT clear or mutate input
        dry_resp = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "stealth_type",
                    "arguments": {
                        "session_id": sid,
                        "ref_id": user_el["ref_id"],
                        "text": "overwrite",
                        "clear_first": True,
                        "dry_run": True,
                    },
                },
            }
        )
        dry_data = json.loads(dry_resp["result"]["content"][0]["text"])
        assert dry_data["status"] == "DRY_RUN"

        # Submit form and verify "keep_me" was preserved
        submit_el = next(el for el in elements if "submit" in el["text"].lower())
        srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "stealth_click",
                    "arguments": {"session_id": sid, "ref_id": submit_el["ref_id"]},
                },
            }
        )
        snap_after = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {"name": "stealth_get_snapshot", "arguments": {"session_id": sid, "include_elements": True}},
            }
        )
        assert "SAVED:keep_me" in json.loads(snap_after["result"]["content"][0]["text"])["markdown"]

        # Coordinate click on Delete Account without confirm_sensitive must trigger warning
        coord_warn = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {
                    "name": "stealth_click",
                    "arguments": {
                        "session_id": sid,
                        "x": del_el["center_x"],
                        "y": del_el["center_y"],
                        "confirm_sensitive": False,
                    },
                },
            }
        )
        coord_data = json.loads(coord_warn["result"]["content"][0]["text"])
        assert coord_data["status"] == "WARNING_SENSITIVE_ACTION_REQUIRES_CONFIRMATION"
    finally:
        srv.close()


def test_multi_session_same_persistent_profile_and_tenant_isolation(
    interactive_server: int, tmp_path: Path
) -> None:
    port = interactive_server
    prof_dir = str(tmp_path / "shared_prof")

    # 1. Two sessions on the same persistent profile must reuse context without lock crash
    srv = CortexaMCPServer()
    try:
        r_a = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {
                        "url": f"http://127.0.0.1:{port}/app",
                        "live": True,
                        "session_id": "sess_a",
                        "headless": True,
                        "user_data_dir": prof_dir,
                    },
                },
            }
        )
        r_b = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {
                        "url": f"http://127.0.0.1:{port}/app",
                        "live": True,
                        "session_id": "sess_b",
                        "headless": True,
                        "user_data_dir": prof_dir,
                    },
                },
            }
        )
        assert r_a["result"]["isError"] is False
        assert r_b["result"]["isError"] is False

        list_r = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {"action": "list", "url": "https://localhost"},
                },
            }
        )
        sids = {s["session_id"] for s in json.loads(list_r["result"]["content"][0]["text"])["sessions"]}
        assert {"sess_a", "sess_b"}.issubset(sids)
    finally:
        srv.close()

    # 2. Cross-tenant isolation on CortexaSaaSGateway POST /mcp
    key_a = f"tenant_a_{secrets.token_hex(4)}"
    key_b = f"tenant_b_{secrets.token_hex(4)}"
    gw = CortexaSaaSGateway(api_keys={key_a: 50, key_b: 50})
    try:
        open_a = gw.handle_request(
            "POST",
            "/mcp",
            headers={"X-API-Key": key_a},
            body={
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {
                        "url": f"http://127.0.0.1:{port}/app",
                        "live": True,
                        "session_id": "secret_sess_a",
                        "headless": True,
                        "user_data_dir": "prof_a",
                    },
                },
            },
        )
        assert open_a["status"] == 200
        assert open_a["body"]["result"]["isError"] is False

        list_b = gw.handle_request(
            "POST",
            "/mcp",
            headers={"X-API-Key": key_b},
            body={
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {"action": "list", "url": "https://localhost"},
                },
            },
        )
        assert list_b["status"] == 200
        b_sessions = json.loads(list_b["body"]["result"]["content"][0]["text"])["sessions"]
        assert all(s["session_id"] != "secret_sess_a" for s in b_sessions)

        # 3. Tenant CDP override rejected
        cdp_attack = gw.handle_request(
            "POST",
            "/mcp",
            headers={"X-API-Key": key_a},
            body={
                "jsonrpc": "2.0",
                "id": 12,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {
                        "url": f"http://127.0.0.1:{port}/app",
                        "live": True,
                        "session_id": "cdp_sess",
                        "cdp_url": "http://127.0.0.1:9222",
                    },
                },
            },
        )
        assert cdp_attack["body"]["result"]["isError"] is True
        assert "CDP connection is disabled" in cdp_attack["body"]["result"]["content"][0]["text"]

        # 4. Tenant user_data_dir escaping tenant root rejected
        escape_attack = gw.handle_request(
            "POST",
            "/mcp",
            headers={"X-API-Key": key_a},
            body={
                "jsonrpc": "2.0",
                "id": 13,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {
                        "url": f"http://127.0.0.1:{port}/app",
                        "live": True,
                        "session_id": "esc_sess",
                        "user_data_dir": str(tmp_path / "outside_root"),
                    },
                },
            },
        )
        assert escape_attack["body"]["result"]["isError"] is True
        assert "escapes isolated tenant root" in escape_attack["body"]["result"]["content"][0]["text"]
    finally:
        gw.close()


def test_reopen_closed_page_and_asgi_body_limit(interactive_server: int, tmp_path: Path) -> None:
    port = interactive_server
    srv = CortexaMCPServer()
    srv.live_sessions.screenshot_dir = tmp_path.resolve()
    sid = f"sess_reopen_{secrets.token_hex(4)}"

    try:
        # 1. Open session
        open_1 = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {
                        "url": f"http://127.0.0.1:{port}/app",
                        "live": True,
                        "session_id": sid,
                        "headless": True,
                    },
                },
            }
        )
        assert open_1["result"]["isError"] is False

        # Close the page tab explicitly behind the scenes
        session = srv.live_sessions._get_session_or_raise(sid)
        srv.live_sessions._run_coro(session.page.close())

        # Reopen with same session_id -> must recover without TargetClosedError
        open_2 = srv.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "stealth_open_page",
                    "arguments": {
                        "url": f"http://127.0.0.1:{port}/app",
                        "live": True,
                        "session_id": sid,
                    },
                },
            }
        )
        assert open_2["result"]["isError"] is False
        reopen_data = json.loads(open_2["result"]["content"][0]["text"])
        assert reopen_data["reused"] is True
        assert "Cortexa Interactive Test App" in reopen_data["title"]
    finally:
        srv.close()

    # 2. Test ASGI > 2MB body returns 413
    api_key = f"key_{secrets.token_hex(4)}"
    gw = CortexaSaaSGateway(api_keys={api_key: 10})

    async def _test_large_body() -> None:
        large_body = b"x" * (2 * 1024 * 1024 + 1024)
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/mcp",
            "headers": [(b"content-type", b"application/json"), (b"x-api-key", api_key.encode("latin-1"))],
        }
        sent = False
        messages: List[Dict[str, Any]] = []

        async def _receive() -> Dict[str, Any]:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": large_body, "more_body": False}
            return {"type": "http.disconnect"}

        async def _send(msg: Dict[str, Any]) -> None:
            messages.append(msg)

        await gw(scope, _receive, _send)
        status = next(m["status"] for m in messages if m["type"] == "http.response.start")
        assert status == 413

    asyncio.run(_test_large_body())
