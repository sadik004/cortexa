"""Locked 5-Gate Verification Suite for TAB 31: Cognitive Typo & Backspace Self-Correction Engine."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.kinematics.cognitive_typos import CognitiveTypoEngine


def test_gate_a_functional_happy_path() -> None:
    engine = CognitiveTypoEngine(base_wpm=70.0, typo_probability=0.20, seed=42)
    target = "Autonomous Biomechanical Browser Engine"
    plan = engine.generate_human_keystroke_plan(target)
    assert any(e["key"] == "Backspace" for e in plan)
    assert engine.reconstruct_final_text(plan) == target


def test_gate_b_edge_case_and_adversarial() -> None:
    with pytest.raises(ValueError, match="typo_probability"):
        CognitiveTypoEngine(typo_probability=0.75)
    zero_typo = CognitiveTypoEngine(typo_probability=0.0, seed=10)
    plan = zero_typo.generate_human_keystroke_plan("StrictPassword!2026#")
    assert not any(e["key"] == "Backspace" for e in plan)
    assert zero_typo.reconstruct_final_text(plan) == "StrictPassword!2026#"


def test_gate_c_sota_mathematical_invariant() -> None:
    engine = CognitiveTypoEngine(typo_probability=0.25, seed=7)
    for sample in ["hello world", "Cortexa_SDK_2026", "moynulsadik75@gmail.com"]:
        plan = engine.generate_human_keystroke_plan(sample)
        assert engine.reconstruct_final_text(plan) == sample
        backspaces = [e for e in plan if e["key"] == "Backspace" and e["event"] == "keydown"]
        for b in backspaces:
            assert b["flight_ms"] >= 200


def test_gate_d_latency_and_memory_leak_guard() -> None:
    engine = CognitiveTypoEngine(typo_probability=0.10, seed=42)
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(250):
        engine.generate_human_keystroke_plan("human_like_typing_stream_verification")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

