from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.contracts.mutation_testing_engine import (

    AdversarialMutationTestingBattery,

    MutationTrialReport,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/contracts/mutation_testing_engine.py").read_text(encoding="utf-8"),

        virtual_rel_path="contracts/mutation_testing_engine.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/contracts/mutation_testing_engine.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['AdversarialMutationTestingBattery', 'MutationTrialReport', '_SingleOperatorMutator']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/contracts/mutation_testing_engine.py: {missing_syms}"





def test_gate_b_100_percent_mutant_kill_verification() -> None:

    battery = AdversarialMutationTestingBattery(min_kill_score_pct=95.0)

    nl = chr(10)

    target_src = nl.join([

        "def is_safe_risk(a: int, b: int) -> bool:",

        "    total = a + b",

        "    return total < 50",

    ])





    def strict_oracle(ns: dict[str, object]) -> None:

        fn = ns["is_safe_risk"]

        assert fn(20, 15) is True

        assert fn(30, 20) is False

        assert fn(20, -5) is True





    rep = battery.evaluate_test_suite(target_src, strict_oracle)

    assert isinstance(rep, MutationTrialReport)

    assert rep.total_mutants == 2

    assert rep.killed_mutants == 2

    assert rep.mutation_kill_score_pct == 100.0

    assert rep.passed_gate is True





def test_gate_c_zero_mock_weak_oracle_detection() -> None:

    battery = AdversarialMutationTestingBattery(min_kill_score_pct=95.0)

    nl = chr(10)

    target_src = nl.join([

        "def calc(x: int) -> int:",

        "    return x + 10",

    ])





    def weak_oracle(ns: dict[str, object]) -> None:

        fn = ns["calc"]

        assert isinstance(fn(5), int)





    rep = battery.evaluate_test_suite(target_src, weak_oracle)

    assert rep.survived_mutants == 1

    assert rep.passed_gate is False





def test_gate_d_boundary_empty_source() -> None:

    battery = AdversarialMutationTestingBattery()

    rep = battery.evaluate_test_suite("", lambda ns: None)

    assert rep.total_mutants == 0

    assert rep.passed_gate is True





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    battery = AdversarialMutationTestingBattery()

    nl = chr(10)

    src = nl.join([

        "def check(x: int) -> bool:",

        "    return (x + 1) > 10",

    ])

    t0 = time.perf_counter()

    for _ in range(100):

        battery.generate_mutants(src)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 25.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
