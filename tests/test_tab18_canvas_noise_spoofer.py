# File: E:\Cortexa\tests\test_tab18_canvas_noise_spoofer.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.canvas_noise_spoofer import Mulberry32CanvasSpoofer


def test_gate_a_solid_buffer_untouched_and_edge_deterministic() -> None:
    solid = [128, 128, 128, 255] * 32
    assert Mulberry32CanvasSpoofer.perturb_rgba_buffer(solid, 99991) == solid

    edge_buf = [10, 20, 30, 255, 200, 210, 220, 255] * 16
    r1 = Mulberry32CanvasSpoofer.perturb_rgba_buffer(edge_buf, 123456)
    r2 = Mulberry32CanvasSpoofer.perturb_rgba_buffer(edge_buf, 123456)
    r3 = Mulberry32CanvasSpoofer.perturb_rgba_buffer(edge_buf, 654321)
    assert r1 == r2
    assert r1 != edge_buf
    assert r1 != r3


def test_gate_b_pixel_clamping_within_0_to_255() -> None:
    extreme = [0, 0, 0, 255, 255, 255, 255, 255] * 16
    out = Mulberry32CanvasSpoofer.perturb_rgba_buffer(extreme, 777)
    assert all(0 <= px <= 255 for px in out)


def test_gate_c_js_script_forbids_math_random() -> None:
    js = Mulberry32CanvasSpoofer.build_init_script(424242)
    assert "0x6D2B79F5" in js
    assert "Math.random" not in js
    assert "getImageData" in js


def test_gate_d_latency_budget() -> None:
    buf = [10, 20, 30, 255, 200, 210, 220, 255] * 64
    t0 = time.perf_counter()
    Mulberry32CanvasSpoofer.perturb_rgba_buffer(buf, 42)
    assert (time.perf_counter() - t0) * 1000.0 < 5.0


def test_gate_e_ast_anti_gaming_gate() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

