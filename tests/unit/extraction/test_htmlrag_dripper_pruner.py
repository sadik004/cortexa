from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.extraction.htmlrag_dripper_pruner import (

    BlockTreePruner,

    BlockTreePruneResult,

    flatten_shadow_dom_and_iframes,

)









def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    src_raw = Path("src/cortexa/extraction/htmlrag_dripper_pruner.py").read_text(encoding="utf-8")

    report = gate.audit_source_text(

        src_raw,

        virtual_rel_path="extraction/htmlrag_dripper_pruner.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['BlockTreePruneResult', 'BlockTreePruner', 'DOMBlockNode', 'Veil_BlockTreePruneResult', 'Veil_BlockTreePruner', 'Veil_flatten_shadow_dom_and_iframes', '_BlockTreeBuilder', 'flatten_shadow_dom_and_iframes', 'lossless_structural_compress']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/extraction/htmlrag_dripper_pruner.py: {missing_syms}"









def test_gate_b_htmlrag_block_pruning_and_quadratic_flops_saving() -> None:

    pruner = BlockTreePruner(token_budget=15)

    noise = "".join(f"<p>Irrelevant boilerplate paragraph number {i} with extra filler words.</p>" for i in range(25))

    html = f"<div><h1>RTX 5090 Benchmark</h1><p>RTX 5090 achieves 240 FPS in 4K rendering.</p>{noise}</div>"

    res = pruner.prune_html(html, query="RTX 5090 FPS benchmark")

    assert isinstance(res, BlockTreePruneResult)

    assert "RTX 5090" in res.pruned_html

    assert res.saved_prefill_flops_pct > 85.0









def test_gate_c_zero_mock_shadow_dom_flattening() -> None:

    raw = "<div><template shadowrootmode='open'><p>Hidden Shadow Price $49</p></template></div>"

    flat, cnt = flatten_shadow_dom_and_iframes(raw)

    assert cnt == 1

    assert "Hidden Shadow Price $49" in flat









def test_gate_d_boundary_empty_html() -> None:

    pruner = BlockTreePruner()

    res = pruner.prune_html("")

    assert res.pruned_html == ""

    assert res.saved_prefill_flops_pct == 0.0









def test_gate_e_ast_anti_gaming_and_latency() -> None:

    pruner = BlockTreePruner(token_budget=30)

    sample = "<section><h2>Title</h2><p>Relevant data point</p></section>" * 20

    t0 = time.perf_counter()

    for _ in range(100):

        pruner.prune_html(sample, query="Relevant data")

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 50.0









def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
