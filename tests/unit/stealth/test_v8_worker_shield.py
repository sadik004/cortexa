"""Locked 5-Gate Verification Suite for TAB 86: V8 Prototype Reflection, Worker Sandbox & DirectWrite Shield."""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.v8_worker_shield import (
    DEFAULT_DIRECTWRITE_FACTORS,
    V8WorkerSubpixelProfile,
    V8WorkerSubpixelShield,
)


def test_v8_worker_subpixel_shield_invariants() -> None:
    profile = V8WorkerSubpixelProfile(
        platform="Win32",
        hardware_concurrency=12,
        device_memory=16,
        session_seed=999,
    )
    shield = V8WorkerSubpixelShield(profile)

    f_arial_1 = shield.compute_font_factor("16px Arial, sans-serif")
    f_arial_2 = shield.compute_font_factor("16px Arial, sans-serif")
    assert f_arial_1 == f_arial_2
    assert f_arial_1 != 1.0
    assert 0.9980 <= f_arial_1 <= 1.0025
    assert shield.compute_font_factor("14px UnknownCustomFont") == 1.0

    combined = shield.build_combined_injection_script()
    assert "__cortexa_v8_shield_active__" in combined
    assert "WeakMap" in combined
    assert "[native code]" in combined
    assert "__cortexa_main_webgl_shield_active__" in combined
    assert "UNMASKED_VENDOR_WEBGL" in combined
    assert "UNMASKED_RENDERER_WEBGL" in combined
    assert "__cortexa_worker_shield_active__" in combined
    assert "OffscreenCanvas" in combined
    assert "hardwareConcurrency', {get: () => 12}" in combined
    assert "__cortexa_subpixel_shield_active__" in combined
    assert "measureText" in combined


def test_gate_a_functional_happy_path() -> None:
    import subprocess

    profile = V8WorkerSubpixelProfile(
        platform="Win32",
        hardware_concurrency=12,
        device_memory=16,
        session_seed=999,
    )
    shield = V8WorkerSubpixelShield(profile)
    f_arial = shield.compute_font_factor("16px Arial, sans-serif")
    assert 0.9980 <= f_arial <= 1.0025 and f_arial != 1.0
    combined = shield.build_combined_injection_script()
    assert "WeakMap" in combined and "OffscreenCanvas" in combined and "measureText" in combined
    proc = subprocess.run(
        ["node", "-e", "const vm = require('vm'); new vm.Script(process.argv[1]);", combined],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"Node vm.Script compilation failed: {proc.stderr}"


def test_gate_b_edge_case_and_adversarial() -> None:
    profile = V8WorkerSubpixelProfile(session_seed=42)
    shield = V8WorkerSubpixelShield(profile)
    # Unknown font returns exactly 1.0
    assert shield.compute_font_factor("") == 1.0
    assert shield.compute_font_factor("ComicSansNonExistent") == 1.0
    # Empty combined script safety
    assert len(shield.build_v8_reflection_script()) > 0
    assert len(shield.build_main_webgl_script()) > 0
    assert len(shield.build_worker_propagation_script()) > 0
    assert len(shield.build_subpixel_font_script()) > 0


def test_gate_c_sota_mathematical_invariant() -> None:
    profile = V8WorkerSubpixelProfile(session_seed=12345)
    shield = V8WorkerSubpixelShield(profile)
    for font_name in DEFAULT_DIRECTWRITE_FACTORS:
        factor = shield.compute_font_factor(f"14px {font_name}")
        assert 0.9980 <= factor <= 1.0025, f"Factor {factor} out of bounds for {font_name}"


def test_gate_d_latency_and_memory_leak_guard() -> None:
    profile = V8WorkerSubpixelProfile(session_seed=100)
    shield = V8WorkerSubpixelShield(profile)
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        _ = shield.build_combined_injection_script()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
