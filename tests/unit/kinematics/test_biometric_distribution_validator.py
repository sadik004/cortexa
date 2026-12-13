from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.kinematics.biometric_distribution_validator import (

    BiometricDistributionValidator,

    ValidationReport,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/kinematics/biometric_distribution_validator.py").read_text(encoding="utf-8"),

        virtual_rel_path="kinematics/biometric_distribution_validator.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/kinematics/biometric_distribution_validator.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['BiometricDistributionValidator', 'ValidationReport']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/kinematics/biometric_distribution_validator.py: {missing_syms}"





def test_gate_b_kolmogorov_smirnov_exact_math() -> None:

    val = BiometricDistributionValidator()

    s1 = [1.0, 2.0, 3.0, 4.0, 5.0]

    s2 = [1.0, 2.0, 3.0, 4.0, 5.0]

    ks = val.compute_two_sample_ks(s1, s2)

    assert ks == 0.0





    s3 = [10.0, 20.0, 30.0]

    ks_disjoint = val.compute_two_sample_ks(s1, s3)

    assert ks_disjoint == 1.0





def test_gate_c_zero_mock_wasserstein_metric() -> None:

    val = BiometricDistributionValidator()

    s1 = [0.0, 10.0]

    s2 = [5.0, 15.0]

    w1 = val.compute_wasserstein_1d(s1, s2)

    assert abs(w1 - 5.0) < 1e-4





def test_gate_d_boundary_empty_inputs_fail_closed() -> None:

    val = BiometricDistributionValidator()

    rep = val.validate([], [1.0, 2.0])

    assert rep.is_valid is False

    assert rep.ks_statistic == 1.0





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    val = BiometricDistributionValidator()

    s1 = [float(i) for i in range(500)]

    s2 = [float(i + 1) for i in range(500)]

    t0 = time.perf_counter()

    rep = val.validate(s1, s2)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert rep.is_valid is True

    assert elapsed_ms < 10.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
