from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.runtime.backpressure_controller import (

    DynamicBackpressureController,

    WatermarkConfig,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/runtime/backpressure_controller.py").read_text(encoding="utf-8"),

        virtual_rel_path="runtime/backpressure_controller.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/runtime/backpressure_controller.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['ConcurrencyGrant', 'DynamicBackpressureController', 'WatermarkConfig']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/runtime/backpressure_controller.py: {missing_syms}"





def test_gate_b_aimd_mathematical_scaling() -> None:

    ctrl = DynamicBackpressureController(WatermarkConfig(min_concurrency=2, max_concurrency=8))

    assert ctrl.current_window == 2

    ctrl.evaluate_capacity(50.0)

    assert ctrl.current_window == 3

    ctrl.evaluate_capacity(90.0)

    assert ctrl.current_window == 2





def test_gate_c_zero_mock_slot_grant_and_release() -> None:

    ctrl = DynamicBackpressureController()

    grant = ctrl.evaluate_capacity(50.0)

    assert grant.granted is True

    assert ctrl.active_workers == 1

    ctrl.release_slot()

    assert ctrl.active_workers == 0





def test_gate_d_boundary_max_concurrency_ceiling() -> None:

    ctrl = DynamicBackpressureController(WatermarkConfig(min_concurrency=2, max_concurrency=4))

    for _ in range(10):

        ctrl.evaluate_capacity(40.0)

    assert ctrl.current_window <= 4





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    ctrl = DynamicBackpressureController()

    t0 = time.perf_counter()

    for _ in range(1000):

        ctrl.evaluate_capacity(60.0)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 5.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
