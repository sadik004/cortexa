"""Live End-to-End Pipeline Integration Tests (Phase 6).

Zero mocks (`unittest.mock` forbidden), zero magic sleeps (`time.sleep`, numeric `asyncio.sleep`,
`wait_for_timeout` forbidden), and real OS loopback TCPServer + live curl_cffi + live headless
Playwright Chromium single-browser pooling.
"""
from __future__ import annotations

import asyncio
from http.server import BaseHTTPRequestHandler
import json
import secrets
import socketserver
import threading
import time
from typing import Any, Dict, List

import pytest

from cortexa.cortexa_facade import Cortexa, ScrapeOptions
from cortexa.gateways.mcp_server import CortexaMCPServer
from cortexa.kinematics.neuromuscular_tremor import MousePoint, generate_pre_click_stream
from cortexa.providers.live_providers import CurlCffiNetworkProvider, PlaywrightBrowserPoolProvider
from cortexa.transport.tier_router import FourTierAcquisitionRouter, TokenBucketRateLimiter


@pytest.fixture(autouse=True)
def _allow_local_test_net(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORTEXA_ALLOW_PRIVATE_NET", "1")


class _ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True


def test_live_curl_cffi_network_provider_roundtrip() -> None:
    nonce = secrets.token_hex(10)
    custom_hdr = f"probe-{secrets.token_hex(6)}"
    cookie_hdr = f"session={secrets.token_hex(6)}"

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            payload = json.dumps(
                {
                    "nonce": nonce,
                    "probe": self.headers.get("X-Probe", ""),
                    "cookie": self.headers.get("Cookie", ""),
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: Any) -> None:
            _ = (format, args)

    with _ThreadedTCPServer(("127.0.0.1", 0), _Handler) as srv:
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            async def _run() -> None:
                prov = CurlCffiNetworkProvider(default_impersonate="chrome124", timeout_sec=10.0)
                try:
                    res = await prov.fetch(
                        f"http://127.0.0.1:{port}/echo",
                        headers={"X-Probe": custom_hdr, "Cookie": cookie_hdr},
                        proxy="direct://local",
                    )
                    assert res["status"] == 200
                    assert res["rtt_ms"] > 0.0
                    data = json.loads(res["body"])
                    assert data == {"nonce": nonce, "probe": custom_hdr, "cookie": cookie_hdr}
                finally:
                    await prov.close()

            asyncio.run(_run())
        finally:
            srv.shutdown()


def test_live_playwright_single_browser_pool_asset_abortion_and_stealth() -> None:
    cookie_tok = f"tok_{secrets.token_hex(8)}"
    secret_heading = f"RENDERED_{secrets.token_hex(8)}"
    hits = {"img": 0, "font": 0}
    lock = threading.Lock()

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path.endswith(".png"):
                with lock:
                    hits["img"] += 1
                self.send_response(200)
                self.send_header("Content-Length", "4")
                self.end_headers()
                self.wfile.write(b"\x89PNG")
                return
            if self.path.endswith(".woff2"):
                with lock:
                    hits["font"] += 1
                self.send_response(200)
                self.send_header("Content-Length", "4")
                self.end_headers()
                self.wfile.write(b"wOF2")
                return

            if f"cf_clearance={cookie_tok}" in self.headers.get("Cookie", ""):
                body = (
                    "<!doctype html><html><head>"
                    "<link rel='preload' as='font' href='/font.woff2' crossorigin>"
                    "</head><body>"
                    f"<main><h1>{secret_heading}</h1><img src='/pic.png'></main>"
                    "</body></html>"
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            chal = (
                "<!doctype html><html><body>"
                "<img src='/pic.png'>"
                f"<script>document.cookie='cf_clearance={cookie_tok}; path=/';"
                "window.location.replace('/protected');</script>"
                "</body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(chal)))
            self.end_headers()
            self.wfile.write(chal)

        def log_message(self, format: str, *args: Any) -> None:
            _ = (format, args)

    with _ThreadedTCPServer(("127.0.0.1", 0), _Handler) as srv:
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            async def _run() -> None:
                pool = PlaywrightBrowserPoolProvider(headless=True, max_contexts=4, allow_images=False)
                try:
                    lease = await pool.solve_clearance(f"http://127.0.0.1:{port}/protected")
                    first_browser_id = id(pool._browser)
                    assert pool.browser_launch_count == 1
                    assert lease.cookies.get("cf_clearance") == cookie_tok
                    assert bool(lease.headers.get("User-Agent"))
                    assert not lease.is_expired()

                    page_res = await pool.fetch_page(f"http://127.0.0.1:{port}/protected")
                    assert pool.browser_launch_count == 1
                    assert id(pool._browser) == first_browser_id
                    assert secret_heading in page_res["body"]
                    assert hits["img"] == 0 and hits["font"] == 0
                    assert pool.blocker.blocked_count >= 1
                finally:
                    await pool.close()
                assert pool.is_running is False

            asyncio.run(_run())
        finally:
            srv.shutdown()


def test_token_bucket_rate_limiter_per_domain_isolation() -> None:
    async def _run() -> None:
        limiter = TokenBucketRateLimiter(default_rpm=600.0)
        assert await limiter.acquire("alpha.example", rpm=600.0, burst=2) == 0.0
        assert await limiter.acquire("alpha.example", rpm=600.0, burst=2) == 0.0

        async def _throttled() -> float:
            t0 = time.perf_counter()
            await limiter.acquire("alpha.example", rpm=600.0, burst=2)
            await limiter.acquire("alpha.example", rpm=600.0, burst=2)
            return time.perf_counter() - t0

        async def _fast_other() -> float:
            t0 = time.perf_counter()
            await limiter.acquire("https://beta.example/path", rpm=600.0, burst=2)
            return time.perf_counter() - t0

        slow_dt, fast_dt = await asyncio.gather(_throttled(), _fast_other())
        assert slow_dt >= 0.15
        assert fast_dt < 0.08

        router = FourTierAcquisitionRouter(rate_limiter=limiter)
        res = await router.execute_cascade_async(
            "https://beta.example/page",
            tier_handlers={"TIER_1_HTTP": lambda _u: {"status": 200, "body": "ok"}},
        )
        assert res["winning_tier"] == "TIER_1_HTTP"

    asyncio.run(_run())


def test_live_end_to_end_2_worker_cortexa_scrape_and_shared_clearance() -> None:
    cookie_secret = f"cf_{secrets.token_hex(10)}"
    body_secret = f"END2END_{secrets.token_hex(8)}"

    class _WAFHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if f"cf_clearance={cookie_secret}" in self.headers.get("Cookie", ""):
                body = (
                    "<!doctype html><html><head><title>Verified</title></head><body>"
                    f"<main><h1>Live Payload {body_secret}</h1>"
                    "<p>High entropy verified technical documentation extracted end-to-end "
                    "through Cortexa distributed clearance bridge and curl_cffi transport.</p></main>"
                    "</body></html>"
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            chal = (
                "<!doctype html><html><head><title>Just a moment...</title></head><body>"
                "<p>cf-turnstile check</p>"
                f"<script>document.cookie='cf_clearance={cookie_secret}; path=/';"
                "if (!window.location.search.includes('done=1')) { window.location.replace('/item?done=1'); }</script>"
                "</body></html>"
            ).encode("utf-8")
            self.send_response(403)
            self.send_header("cf-mitigated", "challenge")
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(chal)))
            self.end_headers()
            self.wfile.write(chal)

        def log_message(self, format: str, *args: Any) -> None:
            _ = (format, args)

    with _ThreadedTCPServer(("127.0.0.1", 0), _WAFHandler) as srv:
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            async def _run() -> None:
                shared: Dict[str, str] = {}
                w1 = Cortexa(shared_store=shared, default_rpm=600.0, headless=True)
                w2 = Cortexa(shared_store=shared, default_rpm=600.0, headless=True)
                target = f"http://127.0.0.1:{port}/item"
                try:
                    r1 = await w1.scrape(target, options=ScrapeOptions(live=True, timeout_seconds=20.0))
                    assert r1.status_code == 200
                    assert r1.is_synthetic is False
                    assert body_secret in r1.data["content"]
                    assert w1.clearance_bridge.stats["challenge_escalations"] == 1
                    assert w1.browser_provider.browser_launch_count == 1
                    assert len(shared) >= 1

                    r2 = await w2.scrape_live(target, timeout_seconds=20.0)
                    assert r2.status_code == 200
                    assert r2.clearance_reused is True
                    assert body_secret in r2.data["content"]
                    assert w2.clearance_bridge.stats["challenge_escalations"] == 0
                    assert w2.browser_provider.browser_launch_count == 0
                finally:
                    await w1.close()
                    await w2.close()

            asyncio.run(_run())
        finally:
            srv.shutdown()


def test_spec_closure_preclick_and_mcp_trigger_webhook() -> None:
    pt = MousePoint(x=5.0, y=15.0, timestamp_ms=2.0)
    assert pt.x == 5.0 and pt.y == 15.0
    stream = generate_pre_click_stream(start=(0.0, 0.0), end=(120.0, 90.0), steps=10, seed=7)
    assert len(stream) >= 10
    assert any(ev.get("type") == "click" for ev in stream)

    token = secrets.token_hex(8)
    received: List[Dict[str, Any]] = []

    class _HookHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            size = int(self.headers.get("Content-Length", "0"))
            received.append(json.loads(self.rfile.read(size).decode("utf-8")))
            resp = json.dumps({"ok": True, "token": token}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        def log_message(self, format: str, *args: Any) -> None:
            _ = (format, args)

    with _ThreadedTCPServer(("127.0.0.1", 0), _HookHandler) as srv:
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            mcp = CortexaMCPServer()
            assert len(mcp.list_tools(profile="full")) >= 39
            tool_names_all = {t["name"] for t in mcp.list_tools(profile="full")}
            assert "audit_live_funnel" in tool_names_all
            assert "consult_expert_council" in tool_names_all
            assert "audit_campaign_roas" in tool_names_all
            assert "audit_n8n_ghl_automation" in tool_names_all
            resp = mcp.handle_jsonrpc(
                {
                    "jsonrpc": "2.0",
                    "id": 77,
                    "method": "tools/call",
                    "params": {
                        "name": "trigger_webhook",
                        "arguments": {
                            "webhook_url": f"http://127.0.0.1:{port}/notify",
                            "allow_private": True,
                            "payload": {"status": "done", "token": token},
                        },
                    },
                }
            )
            assert "error" not in resp and resp["result"]["isError"] is False
            parsed = json.loads(resp["result"]["content"][0]["text"])
            assert parsed["delivered"] is True and parsed["status"] == 200
            assert len(received) == 1 and received[0]["token"] == token
        finally:
            srv.shutdown()
