"""Zero-mock integration tests for SharedChromeCDPHub multi-client tab isolation and lock-free sharing."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import threading
from typing import List, Tuple

import pytest

from cortexa.brain.live_funnel_auditor import LiveFunnelAuditor
from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.contracts.exceptions import CortexaError
from cortexa.session.chrome_cdp_hub import (
    SharedChromeCDPHub,
    discover_running_hub,
    find_free_cdp_port,
    probe_cdp_version,
    validate_cdp_url,
    validate_profile_dir,
)

_GIF_1X1_BYTES = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00!"
    b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)


def _start_dual_client_fixture_server() -> Tuple[ThreadingHTTPServer, str]:
    shop_html = """<!doctype html>
<html>
<head><title>CDP Hub Shop Fixture</title></head>
<body>
  <h1>CDP Hub Shop</h1>
  <script>
    document.cookie = "_fbp=fb.1.1700000000.123456; path=/";
    fetch("/tr?id=7778889990&ev=PageView&eid=cdp-evt-1");
    fetch("/g/collect?v=2&tid=G-CDPHUB1&en=page_view");
  </script>
</body>
</html>"""

    chat_html = """<!doctype html>
<html>
<head><title>CDP Hub Gemini Fixture</title></head>
<body>
  <textarea role="textbox" aria-label="Prompt"></textarea>
  <button type="button" id="sendBtn">Send</button>
  <div id="thread"></div>
  <script>
    document.getElementById("sendBtn").addEventListener("click", () => {
      const box = document.querySelector("[role='textbox']");
      const resp = document.createElement("div");
      resp.setAttribute("data-testid", "model-response");
      resp.textContent = "Shared CDP ACK: " + box.value;
      document.getElementById("thread").appendChild(resp);
    });
  </script>
</body>
</html>"""

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/shop":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(shop_html.encode("utf-8"))
                return
            if path == "/gemini":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(chat_html.encode("utf-8"))
                return
            if path == "/tr":
                self.send_response(204)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                return
            if path == "/g/collect":
                self.send_response(200)
                self.send_header("Content-Type", "image/gif")
                self.end_headers()
                self.wfile.write(_GIF_1X1_BYTES)
                return
            self.send_response(404)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


def test_cdp_hub_security_guards_and_busy_port_auto_skip(tmp_path: Path) -> None:
    with pytest.raises(CortexaError):
        validate_cdp_url("http://evil.example.com:9224")
    with pytest.raises(CortexaError):
        validate_profile_dir(tmp_path / ".." / "escape")

    assert validate_cdp_url("http://127.0.0.1:9224/") == "http://127.0.0.1:9224"

    # Occupy a real TCP port (simulating Brave occupying 9222) and prove auto-skip picks a free port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        busy_port = int(blocker.getsockname()[1])
        chosen = find_free_cdp_port(preferred_port=busy_port, scan_range=10)
        assert chosen != busy_port
        assert chosen > 0


def test_shared_cdp_hub_multi_client_sharing_without_process_singleton_lock(tmp_path: Path) -> None:
    profile_dir = tmp_path / "shared-chrome-profile"
    server, base_url = _start_dual_client_fixture_server()
    hub = SharedChromeCDPHub(profile_dir, preferred_port=9340, headless=True)

    try:
        # 1. Start persistent hub once; second ensure_running() reuses EXACT same PID & port
        ep1 = hub.ensure_running()
        ep2 = hub.ensure_running()
        assert ep1.pid == ep2.pid
        assert ep1.port == ep2.port
        assert ep1.cdp_url == ep2.cdp_url
        assert ep1.ws_debugger_url.startswith("ws://")

        discovered = discover_running_hub(profile_dir)
        assert discovered is not None
        assert discovered.pid == ep1.pid
        assert discovered.cdp_url == ep1.cdp_url

        # 2. Client 1: Cortexa LiveFunnelAuditor attaches over shared CDP Hub without spawning a 2nd Chrome
        auditor = LiveFunnelAuditor(shared_profile_dir=str(profile_dir), timeout_ms=15_000.0)
        audit_res = auditor.audit_funnel(f"{base_url}/shop", now_ts=1_700_000_000.0)
        assert "7778889990" in audit_res.detected_pixel_ids
        assert "G-CDPHUB1" in audit_res.detected_ga4_ids
        assert audit_res.captured_beacon_count >= 2

        # Hub MUST remain alive after Client 1 disconnects!
        assert probe_cdp_version(ep1.cdp_url) is not None

        # 3. Client 2: aci-gate CortexaGeminiWebBridge attaches to the EXACT SAME profile over CDP
        #    (would have crashed with ProcessSingleton lock before M2!)
        from aci_gate.gemini_web_bridge import CortexaGeminiWebBridge

        with CortexaGeminiWebBridge(
            tmp_path,
            chrome_profile_dir=profile_dir,
            target_url=f"{base_url}/gemini",
            headless=True,
            response_timeout_ms=15_000,
        ) as bridge:
            reply = bridge.chat_turn("Hello over Shared CDP Hub", new_thread=True)
            assert "Shared CDP ACK: Hello over Shared CDP Hub" in reply

        # Hub MUST STILL remain alive after Client 2 closes its tab!
        still_alive = discover_running_hub(profile_dir)
        assert still_alive is not None
        assert still_alive.pid == ep1.pid
    finally:
        hub.shutdown()
        server.shutdown()
        server.server_close()

    # After explicit hub.shutdown(), state file & CDP endpoint are cleanly gone
    assert discover_running_hub(profile_dir) is None


def test_arch_gate_clean_for_m2_chrome_cdp_hub() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    gate = ArchitectureAndAntiGamingGate(repo_root / "src" / "cortexa")
    report = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)
    relevant = [
        v
        for v in report.violations
        if v.file_path in (
            "session/chrome_cdp_hub.py",
            "session/__init__.py",
            "session/live_mcp_session.py",
            "brain/live_funnel_auditor.py",
        )
    ]
    assert relevant == [], f"arch_gate violations: {relevant}"

    test_src = Path(__file__).read_text(encoding="utf-8")
    test_violations = gate.audit_source_text(
        test_src,
        virtual_rel_path="tests/integration/test_chrome_cdp_hub.py",
        check_mock=True,
        check_stubs=True,
    )
    assert test_violations == [], f"Test arch_gate violations: {test_violations}"


def test_desktop_launcher_integration_and_closed_fallback(tmp_path: Path) -> None:
    # Reject non-localhost desktop_launcher_url
    with pytest.raises(CortexaError):
        SharedChromeCDPHub(
            tmp_path / "invalid-launcher-profile",
            headless=False,
            desktop_launcher_url="http://evil.example.com:9229",
        )

    launched_event = threading.Event()
    post_calls: List[str] = []

    class _FakeCDPVersionHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/json/version" and launched_event.is_set():
                port = self.server.server_address[1]
                body = json.dumps(
                    {
                        "Browser": "Chrome/131.0.0.0",
                        "webSocketDebuggerUrl": f"ws://127.0.0.1:{port}/devtools/browser/desktop-test",
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(503)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return

    cdp_server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeCDPVersionHandler)
    cdp_port = cdp_server.server_address[1]
    cdp_thread = threading.Thread(target=cdp_server.serve_forever, daemon=True)
    cdp_thread.start()

    class _DesktopLauncherHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            if self.path == "/launch-chrome":
                content_len = int(self.headers.get("Content-Length", "0") or 0)
                if content_len > 0:
                    self.rfile.read(content_len)
                post_calls.append(self.path)
                launched_event.set()
                body = json.dumps(
                    {
                        "status": "LAUNCHED",
                        "cdp_url": f"http://127.0.0.1:{cdp_port}",
                        "pid": 0,
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return

    launcher_server = ThreadingHTTPServer(("127.0.0.1", 0), _DesktopLauncherHandler)
    launcher_port = launcher_server.server_address[1]
    launcher_thread = threading.Thread(target=launcher_server.serve_forever, daemon=True)
    launcher_thread.start()

    profile_dir = tmp_path / "desktop-launched-profile"
    preferred_port = find_free_cdp_port(9450, scan_range=50)
    hub = SharedChromeCDPHub(
        profile_dir,
        preferred_port=preferred_port,
        headless=False,
        startup_timeout_s=5.0,
        chrome_executable=tmp_path / "nonexistent-chrome.exe",
        desktop_launcher_url=f"http://127.0.0.1:{launcher_port}",
    )

    try:
        ep = hub.ensure_running()
        assert post_calls == ["/launch-chrome"]
        assert ep.cdp_url == f"http://127.0.0.1:{cdp_port}"
        assert ep.port == cdp_port
        assert ep.pid == 0
        assert ep.headless is False
        assert ep.browser_version == "Chrome/131.0.0.0"
        assert ep.ws_debugger_url == f"ws://127.0.0.1:{cdp_port}/devtools/browser/desktop-test"

        discovered = discover_running_hub(profile_dir)
        assert discovered is not None
        assert discovered.cdp_url == ep.cdp_url
    finally:
        hub.shutdown()
        launcher_server.shutdown()
        launcher_server.server_close()
        cdp_server.shutdown()
        cdp_server.server_close()

    # Verify clean fallback to local Popen path when desktop_launcher_url is closed
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as closed_sock:
        closed_sock.bind(("127.0.0.1", 0))
        closed_port = int(closed_sock.getsockname()[1])

    fallback_hub = SharedChromeCDPHub(
        tmp_path / "desktop-fallback-profile",
        preferred_port=find_free_cdp_port(9510, scan_range=50),
        headless=False,
        startup_timeout_s=5.0,
        chrome_executable=tmp_path / "missing-chrome.exe",
        desktop_launcher_url=f"http://127.0.0.1:{closed_port}",
    )
    with pytest.raises(CortexaError, match="No Google Chrome or Chromium executable found"):
        fallback_hub.ensure_running()
