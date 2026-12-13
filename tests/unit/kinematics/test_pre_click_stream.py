"""Locked 5-Gate Verification Suite for TAB 28: Pre-Click Deceleration & Anti-Teleport Stream."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.kinematics.pre_click_stream import PreClickStreamGenerator, compute_teleport_click_ratio


def test_gate_a_functional_happy_path() -> None:
    gen = PreClickStreamGenerator(seed=42)
    stream = gen.generate_pre_click_stream((10.0, 15.0), target_bbox=(300.0, 200.0, 100.0, 40.0), steps=20)
    assert stream[-3]["type"] == "mousedown"
    assert stream[-2]["type"] == "mouseup"
    assert stream[-1]["type"] == "click"
    assert 35.0 <= stream[-3]["hover_dwell_ms"] <= 95.0
    assert 45.0 <= stream[-2]["hold_ms"] <= 115.0
    assert compute_teleport_click_ratio(stream) == 0.0


def test_gate_b_edge_case_and_adversarial() -> None:
    teleport_events = [{"type": "click", "x": 100.0, "y": 100.0}]
    assert compute_teleport_click_ratio(teleport_events) == 1.0
    assert compute_teleport_click_ratio([]) == 0.0
    gen = PreClickStreamGenerator(seed=9)
    pts = {gen.sample_target_point_in_box((100.0, 100.0, 80.0, 30.0), seed=i) for i in range(10)}
    assert len(pts) >= 8


def test_gate_c_sota_mathematical_invariant() -> None:
    gen = PreClickStreamGenerator(seed=77)
    stream = gen.generate_pre_click_stream((0.0, 0.0), end=(500.0, 400.0), steps=25)
    moves = [e for e in stream if e["type"] == "mousemove"]
    dip_moves = [e for e in moves if e["phase"] == "deceleration_dip"]
    assert len(dip_moves) >= 3
    for i in range(1, len(stream)):
        assert stream[i]["t_ms"] >= stream[i - 1]["t_ms"]


def test_gate_d_latency_and_memory_leak_guard() -> None:
    gen = PreClickStreamGenerator(seed=12)
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(300):
        gen.generate_pre_click_stream((0.0, 0.0), end=(400.0, 300.0), steps=20)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

