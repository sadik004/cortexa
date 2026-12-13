from __future__ import annotations





import ast

import hashlib





import logging

import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.contracts.sanitized_logger import SanitizedLogFormatter





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/contracts/sanitized_logger.py").read_text(encoding="utf-8"),

        virtual_rel_path="contracts/sanitized_logger.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/contracts/sanitized_logger.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['SanitizedLogFormatter', 'UnifiedProtocolSecurityAuditor']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/contracts/sanitized_logger.py: {missing_syms}"





def test_gate_b_redaction_accuracy() -> None:

    fmt = SanitizedLogFormatter()

    raw = "Proxy auth: http://john:p@ssword123@residential.net:9000"

    clean = fmt.sanitize_message(raw)

    assert "p@ssword123" not in clean

    assert "john:***@" in clean





def test_gate_c_zero_mock_logging_record_integration() -> None:

    fmt = SanitizedLogFormatter("%(message)s")

    rec = logging.LogRecord("test", logging.INFO, "", 0, "Got token: Bearer secret_xyz", (), None)

    formatted = fmt.format(rec)

    assert "secret_xyz" not in formatted

    assert "Bearer ***" in formatted





def test_gate_d_boundary_clean_message_noop() -> None:

    fmt = SanitizedLogFormatter()

    msg = "Clean info message without tokens"

    assert fmt.sanitize_message(msg) == msg





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    fmt = SanitizedLogFormatter()

    t0 = time.perf_counter()

    for _ in range(1000):

        fmt.sanitize_message("Connecting http://u:p@host:80 with Bearer 12345")

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 5.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
