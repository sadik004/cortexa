# File: E:\Cortexa\tests\test_tab20_worker_sandbox_shield.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.coherent_profiles import CoherentProfileLoader
from cortexa.stealth.worker_sandbox_shield import WorkerUniversalShield


def test_gate_a_worker_and_sharedworker_wrapped() -> None:
    profile = CoherentProfileLoader.get_profile("WIN11_EDGE124_INTEL")
    js = WorkerUniversalShield.build_init_script(profile)
    assert "self.navigator" in js
    assert "window.Worker" in js
    assert "window.SharedWorker" in js
    assert "importScripts" in js


def test_gate_b_worker_gpu_matches_main_thread() -> None:
    profile = CoherentProfileLoader.get_profile("WIN11_EDGE124_INTEL")
    js = WorkerUniversalShield.build_init_script(profile)
    assert "Intel(R) Iris(R) Xe Graphics" in js
    assert "37445" in js
    assert "37446" in js


def test_gate_c_supports_es_module_workers() -> None:
    profile = CoherentProfileLoader.get_profile("WIN11_CHROME124_NVIDIA")
    js = WorkerUniversalShield.build_init_script(profile)
    assert '"module"' in js
    assert "URL.createObjectURL" in js


def test_gate_d_latency_budget() -> None:
    profile = CoherentProfileLoader.get_profile("WIN11_CHROME124_NVIDIA")
    t0 = time.perf_counter()
    WorkerUniversalShield.build_init_script(profile)
    assert (time.perf_counter() - t0) * 1000.0 < 2.0


def test_gate_e_ast_anti_gaming_gate() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

