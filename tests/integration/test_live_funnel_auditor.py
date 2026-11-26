"""Real local Broken Shop Gym + Cortexa MCP stdio integration tests for LiveFunnelAuditor.

Zero mocks (no unittest.mock / MagicMock / AsyncMock / patch), zero time.sleep, real local HTTP server + Playwright.
"""
from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import threading
from typing import Dict, Tuple

from cortexa.brain.live_funnel_auditor import (
    FunnelAuditResourceFilter,
    LiveFunnelAuditor,
    inject_attribution_params,
)
from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.contracts.models import QuarantineReason

_GIF_1X1_BYTES = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00!"
    b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)


def _start_broken_shop_gym() -> Tuple[ThreadingHTTPServer, str]:
    """Spin up a real local HTTP server simulating a broken e-commerce funnel with intentional tracking bugs."""
    valid_em_hash = hashlib.sha256(b"customer@broken-shop.test").hexdigest()

    landing_html = f"""<!doctype html>
<html>
<head>
  <title>Broken Shop Gym — Landing</title>
  <link rel="stylesheet" href="/static/theme.css">
  <script src="/gtm.js?id=GTM-GYM123"></script>
</head>
<body>
  <h1>Broken Shop Gym Landing</h1>
  <img src="/static/hero.png" alt="heavy image">
  <script>
    // Persist _fbp and _gcl_aw cookies, intentionally drop wbraid on checkout!
    document.cookie = "_fbp=fb.1.1700000000.99887766; path=/";
    document.cookie = "_gcl_aw=GCL.1700000000.GYM_GCLID_1; path=/";
    window.dataLayer = [{{
      event: "page_view",
      user_data: {{ em: "{valid_em_hash}", ph: "+14155550199" }}
    }}];
    // Fire real HTTP 204 Meta Pixel beacon (missing event_id intentionally!)
    fetch("/tr?id=9988776655&ev=PageView", {{ method: "GET" }});
    // Fire real 1x1 GIF GA4 beacon
    fetch("/g/collect?v=2&tid=G-GYM9999&en=page_view", {{ method: "GET" }});
  </script>
</body>
</html>"""

    checkout_html = """<!doctype html>
<html>
<head><title>Broken Shop Gym — Checkout</title></head>
<body>
  <h1>Thank You for Your Order</h1>
  <script>
    // Fire Purchase Meta Pixel beacon with event_id + value/currency
    fetch("/tr?id=9988776655&ev=Purchase&eid=gym-order-1&cd[value]=49.99&cd[currency]=USD", { method: "GET" });
    // Fire Google Ads conversion beacon preserving gclid (wbraid dropped)
    fetch("/pagead/conversion/112233/?gclid=GYM_GCLID_1", { method: "GET" });
  </script>
</body>
</html>"""

    waf_html = "<html><body><h1>Just a moment...</h1><p>Verify you are a human</p></body></html>"

    class _GymHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path_only = self.path.split("?", 1)[0]
            if path_only == "/landing":
                body = landing_html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)
                return
            if path_only == "/checkout":
                body = checkout_html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)
                return
            if path_only == "/waf":
                body = waf_html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)
                return
            if path_only == "/tr":
                # Real Meta Pixel returns HTTP 204 No Content (0 bytes)
                self.send_response(204)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                return
            if path_only in ("/g/collect", "/pagead/conversion/112233/"):
                # Real Google Analytics / Ads beacons return 200 with 43-byte 1x1 GIF
                self.send_response(200)
                self.send_header("Content-Type", "image/gif")
                self.end_headers()
                self.wfile.write(_GIF_1X1_BYTES)
                return
            if path_only == "/gtm.js":
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript")
                self.end_headers()
                self.wfile.write(b"window.__gtmLoaded = true;")
                return
            if path_only == "/static/hero.png":
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.end_headers()
                self.wfile.write(b"\x89PNG\r\n\x1a\n" + b"\x00" * 512)
                return
            if path_only == "/static/theme.css":
                self.send_response(200)
                self.send_header("Content-Type", "text/css")
                self.end_headers()
                self.wfile.write(b"body { color: #111; }")
                return
            self.send_response(404)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"not found")

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _GymHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


def test_resource_filter_allows_beacons_and_blocks_heavy_media() -> None:
    rf = FunnelAuditResourceFilter()
    assert rf.should_block("https://www.facebook.com/tr?id=123&ev=PageView", "image") is False
    assert rf.should_block("https://analytics.google.com/g/collect?v=2&tid=G-123", "ping") is False
    assert rf.should_block("https://challenges.cloudflare.com/turnstile/v0/api.js", "script") is False
    assert rf.should_block("https://shop.example.com/pixel.gif", "image") is False
    assert rf.should_block("https://cdn.example.com/hero.png", "image") is True
    assert rf.should_block("https://cdn.example.com/font.woff2", "font") is True
    assert rf.should_block("https://cdn.example.com/style.css", "stylesheet") is True
    assert rf.blocked_count == 3
    assert rf.allowed_count == 4

    injected = inject_attribution_params(
        "https://shop.example.com/item?sku=42",
        gclid="G1",
        fbclid="F1",
        wbraid="W1",
    )
    assert "sku=42" in injected
    assert "gclid=G1" in injected
    assert "fbclid=F1" in injected
    assert "wbraid=W1" in injected


def test_live_funnel_auditor_broken_shop_gym_end_to_end() -> None:
    server, base_url = _start_broken_shop_gym()
    try:
        auditor = LiveFunnelAuditor(headless=True, timeout_ms=15_000.0)
        result = auditor.audit_funnel(
            f"{base_url}/landing",
            extra_step_urls=[f"{base_url}/checkout", f"{base_url}/waf"],
            test_gclid="GYM_GCLID_1",
            test_fbclid="GYM_FBCLID_1",
            test_wbraid="GYM_WBRAID_1",
            now_ts=1_700_000_000.0,
        )

        # 1. Tracking IDs detected from real live HTTP traffic
        assert "9988776655" in result.detected_pixel_ids
        assert "G-GYM9999" in result.detected_ga4_ids
        assert "GTM-GYM123" in result.detected_gtm_ids

        # 2. Cookies verified (_fbp & _gcl_aw set; _fbc missing)
        assert result.fbp_cookie_present is True
        assert result.fbc_cookie_present is False
        assert result.gcl_aw_cookie_present is True

        # 3. Heavy assets (hero.png, theme.css) aborted while HTTP 204 & 1x1 GIF beacons captured!
        assert result.blocked_heavy_assets >= 2
        assert result.captured_beacon_count >= 4

        # 4. Meta Pixel PageView lacked event_id -> caught; Purchase carried event_id
        assert result.summary.deduplication.missing_event_id_count >= 1

        # 5. Google Ads: gclid survived via _gcl_aw/beacon, wbraid dropped, plaintext phone leaked!
        assert "gclid" in dict(result.summary.google_ads.persisted_click_ids)
        assert "wbraid" in result.summary.google_ads.lost_click_ids
        assert "em" in result.summary.google_ads.valid_sha256_fields
        assert "ph" in result.summary.google_ads.unhashed_pii_leaks
        assert result.summary.google_ads.passed is False

        # 6. WAF soft-block page quarantined cleanly
        quarantine_reasons = {r.quarantine_reason for r in result.summary.quarantined_records}
        assert QuarantineReason.SOFT_BLOCK_DETECTED in quarantine_reasons

        # 7. Markdown report contains real forensic findings
        assert "9988776655" in result.markdown_report
        assert "Unhashed PII leaked" in result.markdown_report
        assert "wbraid" in result.markdown_report
    finally:
        server.shutdown()
        server.server_close()


def test_cortexa_mcp_stdio_initialize_notification_and_audit_live_funnel() -> None:
    server, base_url = _start_broken_shop_gym()
    repo_root = Path(__file__).resolve().parents[2]
    try:
        rpc_requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "audit_live_funnel",
                    "arguments": {
                        "url": f"{base_url}/landing",
                        "extra_step_urls": [f"{base_url}/checkout"],
                        "test_gclid": "GYM_GCLID_1",
                        "test_wbraid": "GYM_WBRAID_1",
                    },
                },
            },
        ]
        import os

        stdin_payload = "\n".join(json.dumps(r) for r in rpc_requests) + "\n"
        env = dict(os.environ)
        existing_pp = env.get("PYTHONPATH", "")
        src_path = str(repo_root / "src")
        env["PYTHONPATH"] = f"{src_path}{os.pathsep}{existing_pp}" if existing_pp else src_path
        proc = subprocess.run(
            [sys.executable, "-m", "cortexa.gateways.mcp_server"],
            input=stdin_payload,
            capture_output=True,
            text=True,
            cwd=str(repo_root),
            env=env,
            timeout=60,
        )
        assert proc.returncode == 0, f"STDERR: {proc.stderr}"

        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        # Exactly 3 responses (notification #2 must NOT emit a JSON-RPC response!)
        assert len(lines) == 3, f"Expected 3 responses, got {len(lines)}: {lines}"

        init_resp: Dict[str, object] = json.loads(lines[0])
        tools_resp: Dict[str, object] = json.loads(lines[1])
        call_resp: Dict[str, object] = json.loads(lines[2])

        assert init_resp["id"] == 1
        tool_names = {t["name"] for t in tools_resp["result"]["tools"]}  # type: ignore[index]
        assert "audit_live_funnel" in tool_names

        assert call_resp["id"] == 3
        call_result = call_resp["result"]  # type: ignore[index]
        assert call_result["isError"] is False  # type: ignore[index]
        payload = json.loads(call_result["content"][0]["text"])  # type: ignore[index]
        assert "9988776655" in payload["detected_pixel_ids"]
        assert payload["captured_beacon_count"] >= 4
        assert "ph" in payload["summary"]["google_ads"]["unhashed_pii_leaks"]
    finally:
        server.shutdown()
        server.server_close()


def test_arch_gate_clean_for_m1_live_funnel_files() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    gate = ArchitectureAndAntiGamingGate(repo_root / "src" / "cortexa")
    report = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)
    relevant = [
        v
        for v in report.violations
        if v.file_path in ("brain/live_funnel_auditor.py", "brain/__init__.py", "gateways/mcp_server.py")
    ]
    assert relevant == [], f"arch_gate violations: {relevant}"

    test_src = Path(__file__).read_text(encoding="utf-8")
    test_violations = gate.audit_source_text(
        test_src,
        virtual_rel_path="tests/integration/test_live_funnel_auditor.py",
        check_mock=True,
        check_stubs=True,
    )
    assert test_violations == [], f"Test arch_gate violations: {test_violations}"
