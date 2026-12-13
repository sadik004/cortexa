from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.crawl.host_aware_budget_allocator import (

    SampleThenDeepenAllocator,

    compute_shrout_fleiss_icc1,

    spearman_brown_reliability,

)









def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    src_raw = Path("src/cortexa/crawl/host_aware_budget_allocator.py").read_text(encoding="utf-8")

    report = gate.audit_source_text(

        src_raw,

        virtual_rel_path="crawl/host_aware_budget_allocator.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['HostBudgetState', 'SampleThenDeepenAllocator', 'compute_shrout_fleiss_icc1', 'spearman_brown_reliability']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/crawl/host_aware_budget_allocator.py: {missing_syms}"









def test_gate_b_shrout_fleiss_icc1_and_spearman_brown_math() -> None:

    samples = {

        "docs.python.org": [0.92, 0.94, 0.91],

        "spam.example.com": [0.12, 0.15, 0.10],

        "arxiv.org": [0.88, 0.90, 0.89],

    }

    icc1 = compute_shrout_fleiss_icc1(samples)

    rel = spearman_brown_reliability(icc1, 3.0)

    assert icc1 > 0.95

    assert rel > 0.98









def test_gate_c_zero_mock_sample_then_deepen_allocation() -> None:

    alloc = SampleThenDeepenAllocator(probe_k=3, max_host_budget=100, quality_threshold=0.70)

    for s in (0.91, 0.88, 0.95):

        st_good = alloc.record_page_quality("https://arxiv.org/abs/2610.13321", s)

    for s in (0.10, 0.20, 0.15):

        st_bad = alloc.record_page_quality("https://lowquality.biz/p1", s)

    assert st_good.allocated_budget > st_bad.allocated_budget * 3

    assert st_good.is_hidden_gem is True









def test_gate_d_boundary_single_host_safety() -> None:

    assert compute_shrout_fleiss_icc1({"only.one": [0.5, 0.6]}) == 0.0

    assert spearman_brown_reliability(0.0, 3.0) == 0.0









def test_gate_e_ast_anti_gaming_and_latency() -> None:

    alloc = SampleThenDeepenAllocator()

    t0 = time.perf_counter()

    for i in range(500):

        alloc.record_page_quality(f"https://host{i % 20}.org/page", 0.85)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 15.0









def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
