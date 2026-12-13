from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.extraction.search_engine_abstraction import (

    SearchResultItem,

    SelfHealingSearchEngineAbstraction,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/extraction/search_engine_abstraction.py").read_text(encoding="utf-8"),

        virtual_rel_path="extraction/search_engine_abstraction.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/extraction/search_engine_abstraction.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['SEOMiningIntelligenceSuite', 'SearchResultItem', 'SelfHealingSearchEngineAbstraction']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/extraction/search_engine_abstraction.py: {missing_syms}"





def test_gate_b_url_unmasking() -> None:

    engine = SelfHealingSearchEngineAbstraction()

    assert engine.clean_google_url("https://example.com") == "https://example.com"

    assert engine.clean_google_url("/url?q=https://test.com&sa=x") == "https://test.com"





def test_gate_c_zero_mock_ad_filtering() -> None:

    engine = SelfHealingSearchEngineAbstraction()

    raw = [

        {"title": "Ad Product", "url": "https://ad.com", "snippet": "Buy", "sponsored": "true"},

        {"title": "Real Result", "url": "https://real.com", "snippet": "Info", "sponsored": "false"},

    ]

    res = engine.parse_organic_results(raw)

    assert len(res) == 1

    assert res[0].url == "https://real.com"

    assert res[0].rank == 1





def test_gate_d_boundary_empty_input() -> None:

    engine = SelfHealingSearchEngineAbstraction()

    assert engine.parse_organic_results([]) == []





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    engine = SelfHealingSearchEngineAbstraction()

    t0 = time.perf_counter()

    for _ in range(500):

        engine.clean_google_url("/url?q=https://test.com/a/b/c&other=1")

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 5.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
