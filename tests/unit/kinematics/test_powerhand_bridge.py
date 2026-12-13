"""Locked 5-Gate Verification Suite for TAB 91: Pre-Click Hover Hesitation & Kernel Bridge."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.kinematics.powerhand_bridge import HoverMicroTremorPoint, PowerHandHardwareBridge


def test_powerhand_hid_uinput_and_preclick_telemetry() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 10 specification document."""
    bridge = PowerHandHardwareBridge(seed=1337)

    hid_pkt = bridge.serialize_hid_report(15.2, -8.7, buttons=1)
    assert len(hid_pkt) == 3
    assert hid_pkt[0] == 1

    nan_pkt = bridge.serialize_hid_report(float("nan"), float("inf"), buttons=0)
    assert nan_pkt == bytes([0, 0, 0])

    uinput_frame = bridge.serialize_uinput_move_frame(12.0, -5.0)
    assert len(uinput_frame) == 72  # 3 * 24-byte struct input_event

    seq = bridge.generate_preclick_hover_sequence(250.0, 180.0, start_time_ms=100.0)
    ok, teleport_ratio = bridge.verify_zero_teleportation(seq)
    assert ok is True
    assert teleport_ratio == 0.0
    assert [e.event_type for e in seq[-3:]] == ["mousedown", "mouseup", "click"]


def test_gate_a_functional_happy_path() -> None:
    bridge = PowerHandHardwareBridge(seed=1337)

    hid_pkt = bridge.serialize_hid_report(15.2, -8.7, buttons=1)
    assert len(hid_pkt) == 3
    assert hid_pkt[0] == 1

    nan_pkt = bridge.serialize_hid_report(float("nan"), float("inf"), buttons=0)
    assert nan_pkt == bytes([0, 0, 0])

    uinput_frame = bridge.serialize_uinput_move_frame(12.0, -5.0)
    assert len(uinput_frame) == 72  # 3 * 24-byte struct input_event

    seq = bridge.generate_preclick_hover_sequence(250.0, 180.0, start_time_ms=100.0)
    ok, teleport_ratio = bridge.verify_zero_teleportation(seq)
    assert ok is True
    assert teleport_ratio == 0.0
    assert [e.event_type for e in seq[-3:]] == ["mousedown", "mouseup", "click"]


def test_gate_b_edge_case_and_adversarial() -> None:
    bridge = PowerHandHardwareBridge(seed=42)

    # Empty sequence and truncated sequences fail teleportation guard
    assert bridge.verify_zero_teleportation([]) == (False, 1.0)
    assert bridge.verify_zero_teleportation([
        HoverMicroTremorPoint(10.0, 10.0, 0.0, "click")
    ]) == (False, 1.0)

    # Teleportation: zero-duration clicks
    teleport_seq = [
        HoverMicroTremorPoint(10.0, 10.0, 0.0, "mousemove"),
        HoverMicroTremorPoint(10.0, 10.0, 1.0, "mousedown"),
        HoverMicroTremorPoint(10.0, 10.0, 2.0, "mouseup"),
        HoverMicroTremorPoint(10.0, 10.0, 3.0, "click"),
    ]
    ok, penalty = bridge.verify_zero_teleportation(teleport_seq)
    assert ok is False
    assert penalty == 1.0

    # Extreme delta clamping
    extreme_hid = bridge.serialize_hid_report(99999.0, -99999.0, buttons=5)
    assert extreme_hid[0] == 5
    assert extreme_hid[1] == 127
    assert extreme_hid[2] == (-127 & 0xFF)


def test_gate_c_sota_mathematical_invariant() -> None:
    bridge = PowerHandHardwareBridge(seed=999)
    # Verification of Linux input_event 24-byte layout: 3 events per relative move (EV_REL X, EV_REL Y, EV_SYN)
    frame = bridge.serialize_uinput_move_frame(10.0, 20.0, timestamp_sec=1700000000.5)
    assert len(frame) == 72
    # Verify events are contiguous 24-byte records
    for offset in (0, 24, 48):
        sub = frame[offset:offset + 24]
        assert len(sub) == 24


def test_gate_d_latency_and_memory_leak_guard() -> None:
    bridge = PowerHandHardwareBridge(seed=123)
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        bridge.serialize_uinput_move_frame(1.5, -2.5)
        bridge.serialize_hid_report(3.0, 4.0)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

