# File: E:\Cortexa\tests\test_tab24_webrtc_context_guard.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.living_digital_twin import LivingDigitalTwinManager
from cortexa.stealth.webrtc_context_guard import WebRTCLeakMaskAndAssembler


def test_gate_a_sdp_ipv4_leak_sanitization() -> None:
    raw_sdp = (
        "v=0\n"
        "c=IN IP4 192.168.1.44\n"
        "a=candidate:1 1 UDP 2122252543 10.0.0.15 54321 typ host\n"
    )
    cleaned = WebRTCLeakMaskAndAssembler.sanitize_sdp_ips(raw_sdp, "103.145.22.19")
    assert "192.168.1.44" not in cleaned
    assert "10.0.0.15" not in cleaned
    assert "103.145.22.19" in cleaned


def test_gate_b_master_stealth_bundle_topological_order(tmp_path: Path) -> None:
    mgr = LivingDigitalTwinManager(db_path=tmp_path / "twins.db")
    twin = mgr.get_or_create_twin("persona-bundle-01")
    bundle = WebRTCLeakMaskAndAssembler.compile_master_stealth_script(twin, "103.145.22.19")
    assert bundle.index("new WeakMap()") < bundle.index("Object.getPrototypeOf(navigator)")
    assert "WebGL2RenderingContext" in bundle
    assert "RTCPeerConnection.prototype.createOffer" in bundle
    assert "MockSession" not in bundle


def test_gate_c_preserves_non_ip_sdp_lines() -> None:
    sdp = "v=0\ns=-\nt=0 0\n"
    assert WebRTCLeakMaskAndAssembler.sanitize_sdp_ips(sdp, "1.2.3.4") == sdp.strip()


def test_gate_d_bundle_compilation_latency(tmp_path: Path) -> None:
    twin = LivingDigitalTwinManager(db_path=tmp_path / "fast.db").get_or_create_twin("p1")
    t0 = time.perf_counter()
    WebRTCLeakMaskAndAssembler.compile_master_stealth_script(twin)
    assert (time.perf_counter() - t0) * 1000.0 < 5.0


def test_gate_e_ast_anti_gaming_gate() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

