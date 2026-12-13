"""Locked 5-Gate Verification Suite for TAB 46: CVPR 2019 GIoU & Cosine Vision Action Healer."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.session.vision_healer import VisionLanguageActionHealer


def test_gate_a_functional_happy_path() -> None:
    healer = VisionLanguageActionHealer()
    res = healer.evaluate_and_heal_click(
        [0.9, 0.2, 0.1],
        [0.89, 0.22, 0.11],
        (100.0, 100.0, 200.0, 150.0),
        (108.0, 104.0, 208.0, 154.0),
    )
    assert res["decision"] == "PASS"
    assert res["status"] == "HEALED"
    assert res["resolved_coords"] == (158.0, 129.0)


def test_gate_b_edge_case_and_adversarial() -> None:
    healer = VisionLanguageActionHealer()
    assert healer.compute_cosine_similarity([], []) == 0.0
    assert healer.compute_cosine_similarity([0.0, 0.0], [1.0, 2.0]) == 0.0
    bad = healer.evaluate_and_heal_click(
        [1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0],
        (10.0, 10.0, 50.0, 50.0),
        (800.0, 800.0, 900.0, 900.0),
    )
    assert bad["decision"] == "BLOCK" and bad["status"] == "REJECTED"


def test_gate_c_sota_mathematical_invariant() -> None:
    healer = VisionLanguageActionHealer()
    iou_near, giou_near = healer.compute_iou_and_giou((0.0, 0.0, 10.0, 10.0), (12.0, 0.0, 22.0, 10.0))
    iou_far, giou_far = healer.compute_iou_and_giou((0.0, 0.0, 10.0, 10.0), (100.0, 0.0, 110.0, 10.0))
    assert iou_near == 0.0 and iou_far == 0.0
    assert -1.0 <= giou_far < giou_near < 0.0


def test_gate_d_latency_and_memory_leak_guard() -> None:
    healer = VisionLanguageActionHealer()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        healer.evaluate_and_heal_click([0.8, 0.5], [0.79, 0.51], (0, 0, 100, 40), (5, 2, 105, 42))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

