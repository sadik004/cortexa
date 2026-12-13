# File: E:\Cortexa\tests\test_tab15_navigator_mask.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.coherent_profiles import CoherentProfileLoader
from cortexa.stealth.navigator_mask import NavigatorPropertyMask


def test_gate_a_navigator_prototype_patch_invariants() -> None:
    profile = CoherentProfileLoader.get_profile("WIN11_CHROME124_NVIDIA")
    js = NavigatorPropertyMask.build_init_script(profile)
    assert "Object.getPrototypeOf(navigator)" in js
    assert "delete navigator[" in js
    assert "webdriver" in js
    assert '"Win32"' in js
    assert "16" in js


def test_gate_b_macos_profile_reflects_apple_values() -> None:
    profile = CoherentProfileLoader.get_profile("MACOS_SONOMA_SAFARI17_M3")
    js = NavigatorPropertyMask.build_init_script(profile)
    assert '"MacIntel"' in js
    assert '"Apple Computer, Inc."' in js


def test_gate_c_client_hints_high_entropy_hook_present() -> None:
    profile = CoherentProfileLoader.get_profile("WIN11_EDGE124_INTEL")
    js = NavigatorPropertyMask.build_init_script(profile)
    assert "userAgentData" in js
    assert "getHighEntropyValues" in js


def test_gate_d_script_generation_latency() -> None:
    profile = CoherentProfileLoader.get_profile("WIN11_CHROME124_NVIDIA")
    t0 = time.perf_counter()
    NavigatorPropertyMask.build_init_script(profile)
    assert (time.perf_counter() - t0) * 1000.0 < 2.0


def test_gate_e_ast_anti_gaming_gate() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

