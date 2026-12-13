"""Locked 5-Gate Verification Suite for TAB 67: Chromium Memory PID & UI-Trace Watchdog."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.crawler.watchdog import ChromiumMemoryPIDController, UITraceTelemetryVerifier


def test_gate_a_functional_happy_path() -> None:
    pid = ChromiumMemoryPIDController(target_mb=512.0)
    ok = pid.compute_correction(420.0)
    assert ok["action"] == "MAINTAIN_POOL" and ok["should_rotate"] is False

    high = pid.compute_correction(650.0)
    assert high["action"] == "HARD_ROTATE_CONTEXT" and high["should_rotate"] is True


def test_gate_b_edge_case_and_adversarial() -> None:
    verifier = UITraceTelemetryVerifier()
    bot_trace = [{"type": "click", "timestamp_ms": 1000.0, "y": 300}]
    m_bot = verifier.evaluate_trace(bot_trace)
    assert m_bot.teleport_click_ratio == 1.0
    assert m_bot.passes_human_profile is False


def test_gate_c_sota_mathematical_invariant() -> None:
    verifier = UITraceTelemetryVerifier()
    human_trace = [
        {"type": "scroll", "timestamp_ms": 500.0, "screen_frame_ms": 24.5},
        {"type": "mousemove", "timestamp_ms": 850.0, "screen_frame_ms": 23.0},
        {"type": "click", "timestamp_ms": 1000.0, "y": 400, "has_href": True},
    ]
    m_hum = verifier.evaluate_trace(human_trace)
    assert m_hum.teleport_click_ratio == 0.0
    assert m_hum.scroll_to_click_ratio >= 0.2
    assert m_hum.mean_screen_frame_ms >= 20.0
    assert m_hum.passes_human_profile is True


def test_gate_d_latency_and_memory_leak_guard() -> None:
    pid = ChromiumMemoryPIDController()
    verifier = UITraceTelemetryVerifier()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(400):
        pid.compute_correction(550.0)
        verifier.evaluate_trace([{"type": "mousemove", "timestamp_ms": 900.0}, {"type": "scroll", "timestamp_ms": 950.0}, {"type": "click", "timestamp_ms": 1000.0}])
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

