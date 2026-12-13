from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.kinematics.stateful_evasion_tracker import (

    SessionTelemetrySnapshot,

    StatefulEvasionTracker,

    TrackerConfig,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/kinematics/stateful_evasion_tracker.py").read_text(encoding="utf-8"),

        virtual_rel_path="kinematics/stateful_evasion_tracker.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/kinematics/stateful_evasion_tracker.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['SessionTelemetrySnapshot', 'StatefulEvasionTracker', 'TrackerConfig']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/kinematics/stateful_evasion_tracker.py: {missing_syms}"





def test_gate_b_rolling_rpm_and_jitter_sigma_math() -> None:

    tracker = StatefulEvasionTracker(TrackerConfig(min_jitter_sigma_ms=20.0))

    for i in range(6):

        tracker.record_request(float(i * 1.0))

    snap_robotic = tracker.snapshot()

    assert snap_robotic.interval_jitter_sigma_ms == 0.0

    assert snap_robotic.rolling_rpm > 50.0





    tracker_human = StatefulEvasionTracker()

    for ts in (0.0, 0.85, 2.10, 2.75, 4.30, 5.15):

        tracker_human.record_request(ts)

    snap_human = tracker_human.snapshot()

    assert snap_human.interval_jitter_sigma_ms > 100.0

    assert snap_human.adaptive_threat_index < snap_robotic.adaptive_threat_index





def test_gate_c_zero_mock_proxy_rotation_tracking() -> None:

    tracker = StatefulEvasionTracker(initial_proxy="proxy-us-01")

    tracker.register_captcha()

    rep_after_captcha = tracker.snapshot().ip_reputation

    tracker.rotate_proxy("proxy-uk-02")

    snap = tracker.snapshot()

    assert snap.active_proxy_id == "proxy-uk-02"

    assert snap.proxy_rotation_count == 1

    assert snap.ip_reputation > rep_after_captcha





def test_gate_d_boundary_single_request_safety() -> None:

    tracker = StatefulEvasionTracker()

    tracker.record_request(10.0)

    snap = tracker.snapshot()

    assert isinstance(snap, SessionTelemetrySnapshot)

    assert snap.interval_jitter_sigma_ms == 0.0





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    tracker = StatefulEvasionTracker()

    t0 = time.perf_counter()

    for i in range(500):

        tracker.record_request(float(i) * 0.5)

    _ = tracker.snapshot()

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 10.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
