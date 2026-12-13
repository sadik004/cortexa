from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.runtime.chromium_memory_pid import (

    ChromiumMemoryPIDController,

    PIDConfig,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/runtime/chromium_memory_pid.py").read_text(encoding="utf-8"),

        virtual_rel_path="runtime/chromium_memory_pid.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/runtime/chromium_memory_pid.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['ChromiumMemoryPIDController', 'OSResourceGuard', 'PIDActionReport', 'PIDConfig']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/runtime/chromium_memory_pid.py: {missing_syms}"





def test_gate_b_anti_windup_clamping() -> None:

    cfg = PIDConfig(kp=0.01, ki=0.1, setpoint_mb=400.0, i_max=0.3)

    pid = ChromiumMemoryPIDController(cfg)

    for _ in range(50):

        time.sleep(0.002)

        pid.update(1000.0)

    assert abs(pid.integral) <= 0.30001





def test_gate_c_zero_mock_derivative_kick_mitigation() -> None:

    pid = ChromiumMemoryPIDController(PIDConfig(setpoint_mb=400.0, kd=0.01))

    time.sleep(0.01)

    rep1 = pid.update(400.0)

    assert rep1.rss_mb == 400.0

    time.sleep(0.01)

    rep2 = pid.update(450.0)

    assert rep2.d_term > 0.0





def test_gate_d_boundary_zero_dt_handling() -> None:

    pid = ChromiumMemoryPIDController()

    rep1 = pid.update(400.0)

    assert rep1.rss_mb == 400.0

    rep2 = pid.update(400.0)

    assert rep2.control_signal >= 0.0





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    pid = ChromiumMemoryPIDController()

    t0 = time.perf_counter()

    for _ in range(1000):

        pid.update(450.0)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 25.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
