from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.kinematics.saccadic_overshoot import (

    OvershootConfig,

    Point2D,

    SaccadicOvershootCompensator,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/kinematics/saccadic_overshoot.py").read_text(encoding="utf-8"),

        virtual_rel_path="kinematics/saccadic_overshoot.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/kinematics/saccadic_overshoot.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['OvershootConfig', 'Point2D', 'SaccadicOvershootCompensator']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/kinematics/saccadic_overshoot.py: {missing_syms}"





def test_gate_b_overshoot_mathematical_ratios() -> None:

    comp = SaccadicOvershootCompensator(OvershootConfig(overshoot_ratio_min=0.04, overshoot_ratio_max=0.04))

    start = Point2D(x=100.0, y=100.0)

    target = Point2D(x=400.0, y=500.0)

    over = comp.compute_overshoot_point(start, target)

    d = ((target.x - start.x)**2 + (target.y - start.y)**2)**0.5

    d_over = ((over.x - target.x)**2 + (over.y - target.y)**2)**0.5

    assert abs(d_over - (0.04 * d)) < 1e-4





def test_gate_c_zero_mock_slip_distribution() -> None:

    comp = SaccadicOvershootCompensator()

    target = Point2D(x=150.0, y=150.0)

    points = [comp.apply_click_slip(target) for _ in range(500)]

    mean_x = sum(p.x for p in points) / 500.0

    assert abs(mean_x - 150.0) < 0.25





def test_gate_d_micro_movement_threshold() -> None:

    comp = SaccadicOvershootCompensator()

    start = Point2D(x=100.0, y=100.0)

    target = Point2D(x=105.0, y=105.0)

    over = comp.compute_overshoot_point(start, target)

    assert over.x == target.x and over.y == target.y





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    comp = SaccadicOvershootCompensator()

    start = Point2D(x=0.0, y=0.0)

    target = Point2D(x=1000.0, y=1000.0)

    t0 = time.perf_counter()

    for _ in range(1000):

        comp.compute_overshoot_point(start, target)

        comp.apply_click_slip(target)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 15.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
