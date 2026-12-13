"""Locked 5-Gate Verification Suite for TAB 34: OS Virtual Display & CDP Kernel Input Bridge."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.kinematics.input_bridge import CDPAndOSInputBridge, WindowsHighResolutionTimer
from cortexa.kinematics.pre_click_stream import PreClickStreamGenerator


def test_gate_a_functional_happy_path() -> None:
    with WindowsHighResolutionTimer(period_ms=1) as timer:
        assert timer.active is True
    assert timer.active is False

    gen = PreClickStreamGenerator(seed=42)
    raw_stream = gen.generate_pre_click_stream((0.0, 0.0), end=(250.0, 180.0), steps=12)
    bridge = CDPAndOSInputBridge()
    cdp_cmds = bridge.compile_cdp_mouse_batch(raw_stream)
    assert len(cdp_cmds) >= 14
    assert cdp_cmds[-2]["params"]["type"] == "mousePressed"
    assert cdp_cmds[-1]["params"]["type"] == "mouseReleased"
    assert all(c["is_trusted_cdp"] is True for c in cdp_cmds)


def test_gate_b_edge_case_and_adversarial() -> None:
    with pytest.raises(ValueError, match="period_ms"):
        WindowsHighResolutionTimer(period_ms=0)
    bridge = CDPAndOSInputBridge(display=":99")
    probe = bridge.probe_virtual_display()
    assert probe["display"] == ":99"
    assert probe["execution_mode"] in ("LIVE_OS", "CDP_HEADLESS_SAFE")
    assert bridge.compile_cdp_mouse_batch([]) == []


def test_gate_c_sota_mathematical_invariant() -> None:
    bridge = CDPAndOSInputBridge()
    gen = PreClickStreamGenerator(seed=19)
    cdp_cmds = bridge.compile_cdp_mouse_batch(gen.generate_pre_click_stream((10.0, 20.0), end=(300.0, 250.0), steps=15))
    moves = [c for c in cdp_cmds if c["params"]["type"] == "mouseMoved"]
    assert all(c["params"]["button"] == "none" and c["params"]["clickCount"] == 0 for c in moves)
    assert cdp_cmds[-2]["params"]["clickCount"] == 1
    assert cdp_cmds[-1]["params"]["clickCount"] == 1


def test_gate_d_latency_and_memory_leak_guard() -> None:
    bridge = CDPAndOSInputBridge()
    gen = PreClickStreamGenerator(seed=42)
    sample_stream = gen.generate_pre_click_stream((0.0, 0.0), end=(200.0, 200.0), steps=15)
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(400):
        bridge.compile_cdp_mouse_batch(sample_stream)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

