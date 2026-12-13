from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.selectors.selector_memory_store import SQLiteSelectorMemoryStore





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/selectors/selector_memory_store.py").read_text(encoding="utf-8"),

        virtual_rel_path="selectors/selector_memory_store.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/selectors/selector_memory_store.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['PlaybookEntry', 'SQLiteSelectorMemoryStore']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/selectors/selector_memory_store.py: {missing_syms}"





def test_gate_b_sqlite_ranking_score() -> None:

    store = SQLiteSelectorMemoryStore()

    store.record_outcome("shop.com", "checkout", ".btn-primary", success=True)

    store.record_outcome("shop.com", "checkout", ".btn-legacy", success=False)

    assert store.get_best_selector("shop.com", "checkout") == ".btn-primary"





def test_gate_c_zero_mock_persistence() -> None:

    store = SQLiteSelectorMemoryStore()

    assert store.get_best_selector("unknown.com", "action") is None





def test_gate_d_boundary_special_characters_safety() -> None:

    store = SQLiteSelectorMemoryStore()

    inj_selector = "div[data-val='1 OR 1=1']"

    store.record_outcome("test.com", "click", inj_selector, success=True)

    best = store.get_best_selector("test.com", "click")

    assert best == inj_selector





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    store = SQLiteSelectorMemoryStore()

    t0 = time.perf_counter()

    for i in range(500):

        store.record_outcome("bench.com", f"act_{i % 10}", f"#sel_{i % 5}", success=(i % 2 == 0))

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 50.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
