from __future__ import annotations





import ast

import hashlib





import sys

import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.kinematics.win_multimedia_timer import (

    PrecisionSleepStats,

    WindowsMultimediaTimer,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/kinematics/win_multimedia_timer.py").read_text(encoding="utf-8"),

        virtual_rel_path="kinematics/win_multimedia_timer.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/kinematics/win_multimedia_timer.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['CognitiveKeystrokeEngine', 'PrecisionSleepStats', 'TimerResolutionInfo', 'Veil_CognitiveKeystrokeEngine', 'WindowsMultimediaTimer']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/kinematics/win_multimedia_timer.py: {missing_syms}"





def test_gate_b_precision_timing_accuracy() -> None:

    timer = WindowsMultimediaTimer()

    timer.activate()

    try:

        stats = timer.sleep_ms(3.0)

        assert isinstance(stats, PrecisionSleepStats)

        assert stats.actual_ms >= 2.9

        assert stats.actual_ms < 6.0

    finally:

        timer.deactivate()





def test_gate_c_zero_mock_context_manager() -> None:

    with WindowsMultimediaTimer(resolution_ms=1) as t:

        assert t.is_windows == (sys.platform == "win32")

        s = t.sleep_ms(1.5)

        assert s.actual_ms >= 1.4





def test_gate_d_zero_and_negative_duration_handling() -> None:

    timer = WindowsMultimediaTimer()

    stats = timer.sleep_ms(0.0)

    assert stats.actual_ms >= 0.0

    stats_neg = timer.sleep_ms(-5.0)

    assert stats_neg.actual_ms >= 0.0





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    timer = WindowsMultimediaTimer()

    t0 = time.perf_counter()

    timer.activate()

    timer.deactivate()

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 5.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
