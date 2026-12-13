"""Locked 5-Gate Verification Suite for TAB 81: Set-of-Mark VLM Autonomous Browser Agent."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.gateways.vlm_agent import SetOfMarkVLMAgent


CANDIDATES = [
    {"selector": "button#cancel", "text": "Cancel Order", "x": 20, "y": 20, "w": 80, "h": 30},
    {"selector": "button#checkout", "text": "Proceed to Checkout", "x": 300, "y": 500, "w": 140, "h": 40},
]


def test_gate_a_functional_happy_path() -> None:
    agent = SetOfMarkVLMAgent()
    act1 = agent.ground_and_plan("shop.io", "click proceed to checkout", CANDIDATES)
    assert act1.mark_id == 2
    assert act1.selector == "button#checkout"
    assert (act1.center_x, act1.center_y) == (370.0, 520.0)
    assert act1.used_zero_token_cache is False


def test_gate_b_edge_case_and_adversarial() -> None:
    agent = SetOfMarkVLMAgent()
    with pytest.raises(ValueError):
        agent.ground_and_plan("shop.io", "click", [])


def test_gate_c_sota_mathematical_invariant() -> None:
    agent = SetOfMarkVLMAgent()
    agent.ground_and_plan("shop.io", "click proceed to checkout", CANDIDATES)
    act2 = agent.ground_and_plan("shop.io", "click proceed to checkout", CANDIDATES)
    assert act2.used_zero_token_cache is True
    assert act2.selector == "button#checkout"


def test_gate_d_latency_and_memory_leak_guard() -> None:
    agent = SetOfMarkVLMAgent()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(400):
        agent.ground_and_plan("shop.io", "click proceed to checkout", CANDIDATES)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

