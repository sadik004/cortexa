# File: E:\Cortexa\tests\test_tab21_subpixel_font_shield.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.coherent_profiles import CoherentProfileLoader
from cortexa.stealth.subpixel_font_shield import DirectWriteSubpixelFontShield


def test_gate_a_subpixel_calibration_differs_by_os_engine() -> None:
    w_win = DirectWriteSubpixelFontShield.calibrate_width(100.0, "14px Segoe UI", "DirectWrite")
    w_mac = DirectWriteSubpixelFontShield.calibrate_width(100.0, "14px Helvetica", "CoreText")
    assert w_win == 100.18
    assert w_mac == 100.185
    assert w_win != w_mac


def test_gate_b_default_fallback_and_freetype_identity() -> None:
    w_ft = DirectWriteSubpixelFontShield.calibrate_width(100.0, "14px UnknownFont", "FreeType")
    assert w_ft == 100.0


def test_gate_c_js_init_script_patches_measuretext() -> None:
    profile = CoherentProfileLoader.get_profile("WIN11_CHROME124_NVIDIA")
    js = DirectWriteSubpixelFontShield.build_init_script(profile)
    assert "measureText" in js
    assert "Segoe UI" in js


def test_gate_d_latency_budget() -> None:
    t0 = time.perf_counter()
    DirectWriteSubpixelFontShield.calibrate_width(120.0, "16px Arial", "DirectWrite")
    assert (time.perf_counter() - t0) * 1000.0 < 1.0


def test_gate_e_ast_anti_gaming_gate() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

