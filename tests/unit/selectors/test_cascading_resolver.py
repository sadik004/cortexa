from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.selectors.cascading_resolver import (

    CascadingSelfHealingResolver,

    ResolutionResult,

    SelectorTarget,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/selectors/cascading_resolver.py").read_text(encoding="utf-8"),

        virtual_rel_path="selectors/cascading_resolver.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/selectors/cascading_resolver.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['CascadingSelfHealingResolver', 'ResolutionResult', 'SelectorTarget', 'UltimateVisionLanguageActionGuard']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/selectors/cascading_resolver.py: {missing_syms}"





def test_gate_b_4_tier_cascading_priority_order() -> None:

    cache = {"click": ".cached-selector"}

    resolver = CascadingSelfHealingResolver(memory_cache=cache)

    dom = [

        {"css": ".cached-selector", "role": "button", "text": "Purchase"},

        {"css": "#other", "role": "link", "text": "Cancel"},

    ]

    target = SelectorTarget(strict_css="#missing-btn", target_action="click", inner_text="Purchase")

    res = resolver.resolve(target, dom)

    assert res.success is True

    assert res.resolved_tier == "MEMORY"

    assert res.resolved_selector == ".cached-selector"





def test_gate_c_zero_mock_fuzzy_matching() -> None:

    resolver = CascadingSelfHealingResolver()

    dom = [{"css": ".btn-submit-order", "role": "button", "text": "Submit Your Order"}]

    target = SelectorTarget(strict_css="#missing", inner_text="Submit Your Orders")

    res = resolver.resolve(target, dom)

    assert res.success is True

    assert res.resolved_tier == "FUZZY"

    assert res.confidence >= 0.80





def test_gate_d_boundary_empty_dom_failure() -> None:

    resolver = CascadingSelfHealingResolver()

    target = SelectorTarget(strict_css="#test")

    res = resolver.resolve(target, [])

    assert res.success is False

    assert res.confidence == 0.0





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    resolver = CascadingSelfHealingResolver()

    dom = [{"css": f".cls-{i}", "role": "div", "text": f"Item {i}"} for i in range(100)]

    target = SelectorTarget(strict_css="#target", inner_text="Item 99")

    t0 = time.perf_counter()

    res = resolver.resolve(target, dom)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert res.success is True

    assert elapsed_ms < 5.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
