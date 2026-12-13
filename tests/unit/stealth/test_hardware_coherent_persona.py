from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.stealth.hardware_coherent_persona import (

    CoherentPersona,

    HardwareCoherentPersonaGenerator,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/stealth/hardware_coherent_persona.py").read_text(encoding="utf-8"),

        virtual_rel_path="stealth/hardware_coherent_persona.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/stealth/hardware_coherent_persona.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['CoherentPersona', 'FingerprintGenerator', 'FingerprintProfile', 'HardwareCoherentPersonaGenerator', 'OSPlatform', 'Veil_VirtualHardwareSynthesizer', 'VirtualHardwareSynthesizer', 'WebGLMetadata']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/stealth/hardware_coherent_persona.py: {missing_syms}"





def test_gate_b_cross_layer_coherence_rules() -> None:

    gen = HardwareCoherentPersonaGenerator()

    good_win = CoherentPersona(

        os_name="Windows",

        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)",

        hardware_concurrency=8,

        webgl_vendor="Google Inc. (NVIDIA)",

        webgl_renderer="ANGLE (NVIDIA GeForce RTX 3080 Direct3D11)",

        audio_sample_rate=48000,

        screen_width=1920,

        screen_height=1080,

    )

    assert gen.validate_coherence(good_win) is True





def test_gate_c_zero_mock_rejection() -> None:

    gen = HardwareCoherentPersonaGenerator()

    bad_win = CoherentPersona(

        os_name="Windows",

        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)",

        hardware_concurrency=4,

        webgl_vendor="Apple Inc.",

        webgl_renderer="Apple M1",

        audio_sample_rate=44100,

        screen_width=1440,

        screen_height=900,

    )

    assert gen.validate_coherence(bad_win) is False





def test_gate_d_boundary_concurrency_parity() -> None:

    gen = HardwareCoherentPersonaGenerator()

    odd_cpu = CoherentPersona(

        os_name="Windows",

        user_agent="Mozilla/5.0",

        hardware_concurrency=5,

        webgl_vendor="NVIDIA",

        webgl_renderer="ANGLE Direct3D11",

        audio_sample_rate=48000,

        screen_width=1920,

        screen_height=1080,

    )

    assert gen.validate_coherence(odd_cpu) is False





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    gen = HardwareCoherentPersonaGenerator()

    t0 = time.perf_counter()

    p = CoherentPersona(

        os_name="Windows",

        user_agent="Mozilla/5.0",

        hardware_concurrency=8,

        webgl_vendor="NVIDIA",

        webgl_renderer="ANGLE Direct3D11",

        audio_sample_rate=48000,

        screen_width=1920,

        screen_height=1080,

    )

    for _ in range(1000):

        gen.validate_coherence(p)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 5.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
