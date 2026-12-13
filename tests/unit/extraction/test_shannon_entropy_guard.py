from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.extraction.shannon_entropy_guard import (

    EntropyAuditReport,

    ShannonEntropyGuard,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/extraction/shannon_entropy_guard.py").read_text(encoding="utf-8"),

        virtual_rel_path="extraction/shannon_entropy_guard.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/extraction/shannon_entropy_guard.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['EntropyAuditReport', 'QualitySentinel', 'ShannonEntropyGuard']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/extraction/shannon_entropy_guard.py: {missing_syms}"





def test_gate_b_shannon_entropy_exact_math() -> None:

    guard = ShannonEntropyGuard()

    assert abs(guard.calculate_entropy("01010101") - 1.0) < 1e-4

    assert abs(guard.calculate_entropy("ABCDABCD") - 2.0) < 1e-4





def test_gate_c_zero_mock_corpus_classification() -> None:

    guard = ShannonEntropyGuard()

    normal_text = "Cortexa architectural codex strictly enforces clean layer separation and 0 mocks."

    r = guard.audit_content(normal_text)

    assert r.classification == "HEALTHY"

    assert r.is_valid is True





def test_gate_d_boundary_empty_and_noise_handling() -> None:

    guard = ShannonEntropyGuard()

    r_empty = guard.audit_content("")

    assert r_empty.is_valid is False

    assert r_empty.classification == "BLANK_TRAP"





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    guard = ShannonEntropyGuard()

    sample = "Test payload string " * 500

    t0 = time.perf_counter()

    r = guard.audit_content(sample)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert r.is_valid is True

    assert elapsed_ms < 5.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
