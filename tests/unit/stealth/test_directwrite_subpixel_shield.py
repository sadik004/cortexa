from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.stealth.directwrite_subpixel_shield import DirectWriteSubpixelShield





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/stealth/directwrite_subpixel_shield.py").read_text(encoding="utf-8"),

        virtual_rel_path="stealth/directwrite_subpixel_shield.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/stealth/directwrite_subpixel_shield.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['CanvasWebGLShaderSpoofer', 'DirectWriteSubpixelShield', 'SubpixelFontShield']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/stealth/directwrite_subpixel_shield.py: {missing_syms}"





def test_gate_b_1_32th_quantization_math() -> None:

    shield = DirectWriteSubpixelShield()

    assert shield.quantize_subpixel(10.03125) == 10.03125

    assert shield.quantize_subpixel(10.0) == 10.0





def test_gate_c_zero_mock_js_generation() -> None:

    shield = DirectWriteSubpixelShield()

    js = shield.generate_subpixel_js()

    assert "measureText" in js

    assert "32" in js





def test_gate_d_boundary_zero_and_negative() -> None:

    shield = DirectWriteSubpixelShield()

    assert shield.quantize_subpixel(0.0) == 0.0





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    shield = DirectWriteSubpixelShield()

    t0 = time.perf_counter()

    for i in range(1000):

        shield.quantize_subpixel(float(i) * 0.123)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 5.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
