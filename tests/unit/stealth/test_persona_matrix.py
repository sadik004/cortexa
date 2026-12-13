"""Locked 5-Gate Verification Suite for TAB 87: Coherent Hardware Profile Loader & Persona Matrix."""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.persona_matrix import (
    CoherentPersonaProfile,
    PersonaContinuityMatrix,
)


def test_persona_matrix_coherence_and_persistence(tmp_path: Path) -> None:
    matrix = PersonaContinuityMatrix(storage_dir=tmp_path)
    win_prof = matrix.get_or_create_persona("agent_01", os_platform="Win32")
    assert win_prof.os_platform == "Win32"
    assert "Direct3D11" in win_prof.webgl_renderer
    assert len(win_prof.media_devices) == 3
    assert all(len(d.device_id) == 64 for d in win_prof.media_devices)

    reloaded = matrix.get_or_create_persona("agent_01", os_platform="Win32")
    assert reloaded.dna == win_prof.dna

    js = matrix.build_media_devices_injection_script(win_prof)
    assert "enumerateDevices" in js
    assert "Realtek(R) Audio" in js

    contradiction_caught = False
    try:
        bad = CoherentPersonaProfile(
            profile_id="bad_1",
            os_platform="Win32",
            user_agent=win_prof.user_agent,
            webgl_vendor="Google Inc. (Apple)",
            webgl_renderer="ANGLE (Apple, Apple M3 Metal)",
            viewport_width=1920,
            viewport_height=1080,
            device_pixel_ratio=1.0,
            timezone_id="UTC",
            locale="en-US",
            dna=win_prof.dna,
        )
        bad.validate_coherence()
    except ValueError as exc:
        contradiction_caught = "Contradiction" in str(exc)
    assert contradiction_caught is True


def test_gate_a_functional_happy_path(tmp_path: Path) -> None:
    matrix = PersonaContinuityMatrix(storage_dir=tmp_path)
    win_prof = matrix.get_or_create_persona("agent_01", os_platform="Win32")
    assert win_prof.os_platform == "Win32"
    assert "Direct3D11" in win_prof.webgl_renderer
    assert len(win_prof.media_devices) == 3
    assert matrix.get_or_create_persona("agent_01", os_platform="Win32").dna == win_prof.dna
    assert "enumerateDevices" in matrix.build_media_devices_injection_script(win_prof)


def test_gate_b_edge_case_and_adversarial(tmp_path: Path) -> None:
    matrix = PersonaContinuityMatrix(storage_dir=tmp_path)
    mac_prof = matrix.get_or_create_persona("mac_user", os_platform="MacIntel")
    assert mac_prof.os_platform == "MacIntel"
    assert "Apple M3" in mac_prof.webgl_renderer

    # Test contradiction detection
    with pytest.raises(ValueError, match="requires Apple silicon"):
        bad_mac = CoherentPersonaProfile(
            profile_id="bad_mac",
            os_platform="MacIntel",
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
            webgl_vendor="Google Inc. (NVIDIA)",
            webgl_renderer="ANGLE (NVIDIA, NVIDIA GeForce RTX 4090)",
            viewport_width=1920,
            viewport_height=1080,
            device_pixel_ratio=2.0,
            timezone_id="America/New_York",
            locale="en-US",
            dna=mac_prof.dna,
        )
        bad_mac.validate_coherence()


def test_gate_c_sota_mathematical_invariant(tmp_path: Path) -> None:
    matrix = PersonaContinuityMatrix(storage_dir=tmp_path)
    p1 = matrix.get_or_create_persona("user_unique_1")
    p2 = matrix.get_or_create_persona("user_unique_2")
    assert p1.dna != p2.dna
    assert 40.0 <= p1.dna.base_wpm <= 140.0
    assert 40.0 <= p2.dna.base_wpm <= 140.0
    assert all(len(d.device_id) == 64 for d in p1.media_devices)


def test_gate_d_latency_and_memory_leak_guard(tmp_path: Path) -> None:
    matrix = PersonaContinuityMatrix(storage_dir=tmp_path)
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(200):
        _ = matrix.get_or_create_persona(f"bench_user_{i % 10}")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
