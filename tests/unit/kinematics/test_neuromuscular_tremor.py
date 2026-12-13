from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.kinematics.neuromuscular_tremor import (

    NeuromuscularTremorEngine,

    TrajectoryPoint,

    TremorConfig,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/kinematics/neuromuscular_tremor.py").read_text(encoding="utf-8"),

        virtual_rel_path="kinematics/neuromuscular_tremor.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/kinematics/neuromuscular_tremor.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['CostelloSaccadicBezierEngine', 'NeuromuscularTremorEngine', 'TrajectoryPoint', 'TremorConfig']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/kinematics/neuromuscular_tremor.py: {missing_syms}"





def test_gate_b_harris_wolpert_sdn_mathematical_scaling() -> None:

    engine = NeuromuscularTremorEngine(TremorConfig(k_sdn=0.05, baseline_variance=0.1))

    pts_static = [TrajectoryPoint(x=50.0, y=50.0, timestamp_ms=float(i * 10)) for i in range(100)]

    pts_dynamic = [TrajectoryPoint(x=float(i * 15), y=float(i * 15), timestamp_ms=float(i * 10)) for i in range(100)]

    out_static = engine.inject_tremor(pts_static)

    out_dynamic = engine.inject_tremor(pts_dynamic)

    dev_static = sum(abs(p.x - o.x) for p, o in zip(out_static, pts_static)) / 100.0

    dev_dynamic = sum(abs(p.x - o.x) for p, o in zip(out_dynamic, pts_dynamic)) / 100.0

    assert dev_dynamic > dev_static * 1.5





def test_gate_c_zero_mock_live_execution() -> None:

    engine = NeuromuscularTremorEngine()

    pts = [TrajectoryPoint(x=10.0, y=20.0, timestamp_ms=float(i * 16)) for i in range(20)]

    out = engine.inject_tremor(pts)

    assert len(out) == 20

    assert isinstance(out[0], TrajectoryPoint)





def test_gate_d_boundary_clamping_and_single_point_safety() -> None:

    engine = NeuromuscularTremorEngine()

    single = [TrajectoryPoint(x=100.0, y=100.0, timestamp_ms=0.0)]

    res = engine.inject_tremor(single)

    assert len(res) == 1

    empty = engine.inject_tremor([])

    assert len(empty) == 0





def test_gate_e_ast_anti_gaming_and_latency_budget() -> None:

    engine = NeuromuscularTremorEngine()

    pts = [TrajectoryPoint(x=float(i), y=float(i), timestamp_ms=float(i * 10)) for i in range(1000)]

    t0 = time.perf_counter()

    res = engine.inject_tremor(pts)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert len(res) == 1000

    assert elapsed_ms < 10.0, f"Latency violation: {elapsed_ms} ms exceeds 10.0 ms SLA"





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
