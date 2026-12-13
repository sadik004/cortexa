from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.runtime.kernel_input_bridge import (

    HardwareEventRecord,

    OSKernelHardwareInputBridge,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/runtime/kernel_input_bridge.py").read_text(encoding="utf-8"),

        virtual_rel_path="runtime/kernel_input_bridge.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/runtime/kernel_input_bridge.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['FPGAPCIeDMAHardwareBridge', 'HardwareEventRecord', 'OSKernelHardwareInputBridge']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/runtime/kernel_input_bridge.py: {missing_syms}"





def test_gate_b_kernel_bridge_dispatch() -> None:

    bridge = OSKernelHardwareInputBridge()

    rec = bridge.send_mouse_move(100, 200)

    assert isinstance(rec, HardwareEventRecord)

    assert rec.success is True





def test_gate_c_zero_mock_struct_integrity() -> None:

    bridge = OSKernelHardwareInputBridge(force_fallback=True)

    rec = bridge.send_mouse_move(0, 0)

    assert rec.bridge_type == "CDP_FALLBACK"





def test_gate_d_boundary_coordinate_clamping() -> None:

    bridge = OSKernelHardwareInputBridge()

    rec = bridge.send_mouse_move(-10, -20)

    assert rec.success is True

    assert rec.x == 0 and rec.y == 0





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    bridge = OSKernelHardwareInputBridge()

    t0 = time.perf_counter()

    for _ in range(500):

        bridge.send_mouse_move(50, 50)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 10.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
