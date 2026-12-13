from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.contracts.exceptions import BrowserProviderError

from cortexa.providers.cloud_browser_matrix import (

    CloudBrowserBrokerMatrix,

    ProviderStatus,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/providers/cloud_browser_matrix.py").read_text(encoding="utf-8"),

        virtual_rel_path="providers/cloud_browser_matrix.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/providers/cloud_browser_matrix.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['CloudBrowserBrokerMatrix', 'ProviderStatus']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/providers/cloud_browser_matrix.py: {missing_syms}"





def test_gate_b_failover_priority_cascade() -> None:

    matrix = CloudBrowserBrokerMatrix()

    assert matrix.get_best_provider() == "patchright"

    for _ in range(3):

        matrix.report_outcome("patchright", False, 100.0)

    assert matrix.get_best_provider() == "camoufox"

    for _ in range(3):

        matrix.report_outcome("camoufox", False, 120.0)

    assert matrix.get_best_provider() == "cloud_cluster"





def test_gate_c_zero_mock_recovery() -> None:

    matrix = CloudBrowserBrokerMatrix()

    matrix.report_outcome("patchright", False, 100.0)

    matrix.report_outcome("patchright", True, 40.0)

    assert matrix.providers["patchright"].consecutive_failures == 0





def test_gate_d_boundary_all_unhealthy_fallback() -> None:

    matrix = CloudBrowserBrokerMatrix()

    for p in ["patchright", "camoufox", "cloud_cluster"]:

        for _ in range(3):

            matrix.report_outcome(p, False, 500.0)

    with pytest.raises(BrowserProviderError):

        matrix.get_best_provider()





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    matrix = CloudBrowserBrokerMatrix()

    t0 = time.perf_counter()

    for _ in range(1000):

        matrix.get_best_provider()

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 5.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
