from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.kinematics.vlm_action_guard import (

    UltimateVisionLanguageActionGuard,

    VLMActionVerdict,

    VLMGuardDiscrepancyException,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/kinematics/vlm_action_guard.py").read_text(encoding="utf-8"),

        virtual_rel_path="kinematics/vlm_action_guard.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/kinematics/vlm_action_guard.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['UltimateVisionLanguageActionGuard', 'VLMActionVerdict', 'VLMGuardDiscrepancyException']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/kinematics/vlm_action_guard.py: {missing_syms}"





def test_gate_b_discrepancy_exception_on_deceptive_visual_label() -> None:

    guard = UltimateVisionLanguageActionGuard(min_text_similarity=0.65)

    caught = False

    try:

        guard.evaluate_and_heal_click(

            vec_intended=(1.0, 0.0),

            vec_scanned=(1.0, 0.0),

            box_intended=(100.0, 100.0, 200.0, 150.0),

            box_scanned=(100.0, 100.0, 200.0, 150.0),

            dom_text="Cancel Subscription",

            visual_ocr_text="Upgrade Annual Plan $999",

        )

    except VLMGuardDiscrepancyException as exc:

        caught = exc.similarity < 0.65

    assert caught is True





def test_gate_c_zero_mock_giou_and_centroid_healing() -> None:

    guard = UltimateVisionLanguageActionGuard()

    verdict = guard.evaluate_and_heal_click(

        vec_intended=(0.9, 0.1, 0.0),

        vec_scanned=(0.88, 0.12, 0.0),

        box_intended=(100.0, 100.0, 200.0, 200.0),

        box_scanned=(110.0, 105.0, 210.0, 205.0),

        dom_text="Place Order",

        visual_ocr_text="Place Order",

    )

    assert isinstance(verdict, VLMActionVerdict)

    assert verdict.status == "HEALED"

    assert verdict.resolved_coords == (160.0, 155.0)





def test_gate_d_boundary_zero_vector_handling() -> None:

    guard = UltimateVisionLanguageActionGuard()

    assert guard.compute_cosine_similarity((0.0, 0.0), (1.0, 1.0)) == 0.0





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    guard = UltimateVisionLanguageActionGuard()

    t0 = time.perf_counter()

    for _ in range(500):

        guard.evaluate_and_heal_click(

            (1.0, 0.0),

            (0.98, 0.02),

            (10.0, 10.0, 50.0, 50.0),

            (12.0, 10.0, 52.0, 50.0),

            "Submit",

            "Submit",

        )

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 15.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
