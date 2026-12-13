from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.extraction.ssr_csr_drift_detector import DualEngineSSRCSRDriftAuditor





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/extraction/ssr_csr_drift_detector.py").read_text(encoding="utf-8"),

        virtual_rel_path="extraction/ssr_csr_drift_detector.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/extraction/ssr_csr_drift_detector.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['DriftReport', 'DualEngineSSRCSRDriftAuditor']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/extraction/ssr_csr_drift_detector.py: {missing_syms}"





def test_gate_b_jaccard_math_accuracy() -> None:

    auditor = DualEngineSSRCSRDriftAuditor()

    s1 = "word1 word2 word3"

    s2 = "word2 word3 word4"

    rep = auditor.audit_drift(s1, s2)

    assert abs(rep.jaccard_similarity - 0.5) < 1e-4

    assert rep.verdict == "HEAVY_HYDRATION"





def test_gate_c_zero_mock_cloaking_detection() -> None:

    auditor = DualEngineSSRCSRDriftAuditor()

    ssr = "bot honeypot fake content"

    csr = "real user authenticated shopping cart page"

    rep = auditor.audit_drift(ssr, csr)

    assert rep.verdict == "CLOAKING_DETECTED"





def test_gate_d_boundary_empty_inputs() -> None:

    auditor = DualEngineSSRCSRDriftAuditor()

    rep = auditor.audit_drift("", "")

    assert rep.jaccard_similarity == 1.0





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    auditor = DualEngineSSRCSRDriftAuditor()

    t0 = time.perf_counter()

    for _ in range(500):

        auditor.audit_drift("sample html doc", "sample html document")

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 10.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
