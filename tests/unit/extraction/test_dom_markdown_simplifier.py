from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.extraction.dom_markdown_simplifier import (

    DOMToMarkdownSimplifier,

    SimplifiedMarkdownReport,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/extraction/dom_markdown_simplifier.py").read_text(encoding="utf-8"),

        virtual_rel_path="extraction/dom_markdown_simplifier.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/extraction/dom_markdown_simplifier.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['DOMToMarkdownSimplifier', 'SimplifiedMarkdownReport', '_DOMMarkdownParser']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/extraction/dom_markdown_simplifier.py: {missing_syms}"





def test_gate_b_boilerplate_and_honeypot_pruning() -> None:

    simplifier = DOMToMarkdownSimplifier()

    html = (

        "<nav>Menu Link 1 Menu Link 2</nav>"

        "<script>window.track=123456;</script>"

        "<div style='display:none'>Honeypot Trap Link</div>"

        "<article><h1>Quantum Engine</h1><p>Read the <a href='https://cortexa.ai/docs'>Manual</a>.</p></article>"

        "<footer>Copyright 2026</footer>"

    )

    rep = simplifier.simplify(html)

    assert isinstance(rep, SimplifiedMarkdownReport)

    assert "# Quantum Engine" in rep.markdown

    assert "[Manual](https://cortexa.ai/docs)" in rep.markdown

    assert "Honeypot Trap" not in rep.markdown

    assert "Menu Link" not in rep.markdown

    assert rep.honeypots_removed == 1

    assert rep.boilerplate_nodes_removed >= 3

    assert rep.token_reduction_pct > 40.0





def test_gate_c_zero_mock_list_conversion() -> None:

    simplifier = DOMToMarkdownSimplifier()

    rep = simplifier.simplify("<ul><li>Item A</li><li>Item B</li></ul>")

    assert "- Item A" in rep.markdown

    assert "- Item B" in rep.markdown





def test_gate_d_boundary_empty_html() -> None:

    simplifier = DOMToMarkdownSimplifier()

    rep = simplifier.simplify("")

    assert rep.markdown == ""

    assert rep.token_reduction_pct == 0.0





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    simplifier = DOMToMarkdownSimplifier()

    payload = "<div><h2>Title</h2><p>Paragraph content</p></div>" * 50

    t0 = time.perf_counter()

    rep = simplifier.simplify(payload)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert len(rep.markdown) > 100

    assert elapsed_ms < 15.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
