from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.extraction.js_ast_deobfuscator import JavaScriptASTDeobfuscator





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/extraction/js_ast_deobfuscator.py").read_text(encoding="utf-8"),

        virtual_rel_path="extraction/js_ast_deobfuscator.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/extraction/js_ast_deobfuscator.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['DeobfuscateReport', 'JavaScriptASTDeobfuscator', 'NLPIntentParser']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/extraction/js_ast_deobfuscator.py: {missing_syms}"





def test_gate_b_proxy_string_inlining() -> None:

    deobf = JavaScriptASTDeobfuscator()

    src = "const a = decode('0x0');"

    res, cnt = deobf.inline_string_lookups(src, {"0x0": "unmasked"})

    assert cnt == 1

    assert "unmasked" in res





def test_gate_c_zero_mock_dead_code_elimination() -> None:

    deobf = JavaScriptASTDeobfuscator()

    src = "if (false) { doBad(); } console.log('ok');"

    res, cnt = deobf.eliminate_dead_code(src)

    assert cnt == 1

    assert "doBad" not in res

    assert "ok" in res





def test_gate_d_boundary_clean_code_noop() -> None:

    deobf = JavaScriptASTDeobfuscator()

    src = "console.log('clean');"

    res, cnt = deobf.inline_string_lookups(src, {})

    assert res == src

    assert cnt == 0





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    deobf = JavaScriptASTDeobfuscator()

    t0 = time.perf_counter()

    for _ in range(500):

        deobf.inline_string_lookups("var x = fn('0x1');", {"0x1": "val"})

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 10.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
