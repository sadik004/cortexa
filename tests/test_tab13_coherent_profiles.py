# File: E:\Cortexa\tests\test_tab13_coherent_profiles.py
from __future__ import annotations

import dataclasses
import time
from pathlib import Path

import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.contracts.exceptions import ConfigurationError
from cortexa.stealth.coherent_profiles import CoherentProfileLoader


def test_gate_a_all_builtin_profiles_pass_coherence() -> None:
    for pid, profile in CoherentProfileLoader.PROFILES.items():
        assert profile.validate_coherence() is True
        assert profile.profile_id == pid


def test_gate_b_rejects_contradictory_chimera_profiles() -> None:
    win_profile = CoherentProfileLoader.get_profile("WIN11_CHROME124_NVIDIA")
    with pytest.raises(ConfigurationError):
        dataclasses.replace(win_profile, webgl_renderer="Apple M3").validate_coherence()
    with pytest.raises(ConfigurationError):
        dataclasses.replace(win_profile, font_subpixel_engine="CoreText").validate_coherence()
    with pytest.raises(ConfigurationError):
        dataclasses.replace(win_profile, hardware_concurrency=7).validate_coherence()


def test_gate_c_unknown_profile_id_raises_configuration_error() -> None:
    with pytest.raises(ConfigurationError):
        CoherentProfileLoader.get_profile("NON_EXISTENT_OS")


def test_gate_d_deterministic_selection_and_latency() -> None:
    t0 = time.perf_counter()
    p1 = CoherentProfileLoader.select_deterministic("session-dhaka-99")
    p2 = CoherentProfileLoader.select_deterministic("session-dhaka-99")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert p1 == p2
    assert elapsed_ms < 2.0


def test_gate_e_ast_anti_gaming_gate() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

