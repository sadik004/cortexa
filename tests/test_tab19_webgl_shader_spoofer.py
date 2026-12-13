# File: E:\Cortexa\tests\test_tab19_webgl_shader_spoofer.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.coherent_profiles import CoherentProfileLoader
from cortexa.stealth.webgl_shader_spoofer import WebGLVendorRendererSpoofer


def test_gate_a_webgl1_and_webgl2_patched() -> None:
    profile = CoherentProfileLoader.get_profile("WIN11_CHROME124_NVIDIA")
    js = WebGLVendorRendererSpoofer.build_init_script(profile)
    assert "37445" in js
    assert "37446" in js
    assert "WebGLRenderingContext.prototype" in js
    assert "WebGL2RenderingContext.prototype" in js
    assert "NVIDIA GeForce RTX 3060" in js


def test_gate_b_macos_apple_m3_renderer() -> None:
    profile = CoherentProfileLoader.get_profile("MACOS_SONOMA_SAFARI17_M3")
    js = WebGLVendorRendererSpoofer.build_init_script(profile)
    assert '"Apple Inc."' in js
    assert '"Apple GPU"' in js


def test_gate_c_native_cloak_registration() -> None:
    profile = CoherentProfileLoader.get_profile("WIN11_EDGE124_INTEL")
    js = WebGLVendorRendererSpoofer.build_init_script(profile)
    assert "__cortexaRegisterNativeFn" in js


def test_gate_d_latency_budget() -> None:
    profile = CoherentProfileLoader.get_profile("WIN11_CHROME124_NVIDIA")
    t0 = time.perf_counter()
    WebGLVendorRendererSpoofer.build_init_script(profile)
    assert (time.perf_counter() - t0) * 1000.0 < 2.0


def test_gate_e_ast_anti_gaming_gate() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

