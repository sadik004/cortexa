from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.kinematics.gaze_physics import (

    GazeConfig,

    NewtonianGazeEngine,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/kinematics/gaze_physics.py").read_text(encoding="utf-8"),

        virtual_rel_path="kinematics/gaze_physics.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/kinematics/gaze_physics.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['CognitiveGazePhysics', 'GazeConfig', 'GazeFixation', 'NewtonianGazeEngine']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/kinematics/gaze_physics.py: {missing_syms}"





def test_gate_b_poisson_foveal_pause_distribution() -> None:

    engine = NewtonianGazeEngine(GazeConfig(mean_fixation_ms=200.0))

    samples = [engine.sample_foveal_pause() for _ in range(500)]

    mean_val = sum(samples) / 500.0

    assert 180.0 <= mean_val <= 220.0





def test_gate_c_zero_mock_sensor_jitter() -> None:

    engine = NewtonianGazeEngine()

    x, y = 50.0, 75.0

    perturbed = [engine.apply_sensor_quantization(x, y) for _ in range(50)]

    assert any(p != (x, y) for p in perturbed)





def test_gate_d_boundary_jitter_disabled() -> None:

    engine = NewtonianGazeEngine(GazeConfig(sensor_jitter_enabled=False))

    p = engine.apply_sensor_quantization(10.0, 20.0)

    assert p == (10.0, 20.0)





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    engine = NewtonianGazeEngine()

    t0 = time.perf_counter()

    for _ in range(2000):

        engine.sample_foveal_pause()

        engine.apply_sensor_quantization(50.0, 50.0)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 15.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
