"""Locked 5-Gate Verification Suite for TAB 30: Weibull Digraph Keystroke Dynamics Engine."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.kinematics.keystroke_dynamics import WeibullKeystrokeEngine


def test_gate_a_functional_happy_path() -> None:
    engine = WeibullKeystrokeEngine(seed=42)
    seq = engine.generate_typing_sequence("Cortexa2026")
    assert len(seq) == 22
    typed = "".join(e["key"] for e in seq if e["event"] == "keydown")
    assert typed == "Cortexa2026"
    for i in range(1, len(seq)):
        assert seq[i]["timestamp_ms"] >= seq[i - 1]["timestamp_ms"]


def test_gate_b_edge_case_and_adversarial() -> None:
    with pytest.raises(ValueError, match="Weibull"):
        WeibullKeystrokeEngine(w_shape=0.0)
    engine = WeibullKeystrokeEngine(seed=7)
    assert engine.generate_typing_sequence("") == []
    assert engine.get_qwerty_distance("a", "a") == 0.0
    assert engine.get_qwerty_distance("q", "p") == 9.0


def test_gate_c_sota_mathematical_invariant() -> None:
    engine = WeibullKeystrokeEngine(seed=99)
    near_seq = engine.generate_typing_sequence("fgfgfgfgfgfgfgfgfgfg", seed=10)
    far_seq = engine.generate_typing_sequence("qpqpqpqpqpqpqpqpqpqp", seed=10)
    near_flights = [e["flight_ms"] for e in near_seq if e["event"] == "keydown"]
    far_flights = [e["flight_ms"] for e in far_seq if e["event"] == "keydown"]
    assert sum(far_flights) > sum(near_flights)


def test_gate_d_latency_and_memory_leak_guard() -> None:
    engine = WeibullKeystrokeEngine(seed=42)
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(300):
        engine.generate_typing_sequence("autonomous_browser_engine@cortexa.ai")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

