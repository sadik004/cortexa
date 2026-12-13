from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.extraction.dataman_rag_chunker import (

    DataQuarantineGate,

    HierarchicalRAGChunker,

    dataman_sampling_probabilities,

)









def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    src_raw = Path("src/cortexa/extraction/dataman_rag_chunker.py").read_text(encoding="utf-8")

    report = gate.audit_source_text(

        src_raw,

        virtual_rel_path="extraction/dataman_rag_chunker.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['DataQuarantineGate', 'HierarchicalRAGChunker', 'QuarantineVerdict', 'SemanticRAGChunk', 'Veil_DataQuarantineGate', 'dataman_sampling_probabilities']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/extraction/dataman_rag_chunker.py: {missing_syms}"









def test_gate_b_dataman_eq5_softmax_temperature_math() -> None:

    probs = dataman_sampling_probabilities([0.9, 0.2, 0.1], temperature=0.25)

    assert abs(sum(probs) - 1.0) < 1e-4

    assert probs[0] > 0.85









def test_gate_c_zero_mock_breadcrumb_chunking_and_quarantine() -> None:

    chunker = HierarchicalRAGChunker(max_tokens=30)

    nl = chr(10)

    md = nl.join([

        "# Hardware Guide",

        "## GPU Architecture",

        "The RTX 4090 features 16384 CUDA cores and 24GB GDDR6X memory.",

    ])

    chunks = chunker.chunk_markdown(md)

    assert len(chunks) == 1

    assert chunks[0].heading_breadcrumb == "Hardware Guide > GPU Architecture"

    assert "[Hardware Guide > GPU Architecture]" in chunks[0].content





    qgate = DataQuarantineGate(min_chars=15)

    ok, _ = qgate.evaluate_payload("Valid product description with rich specs", price_value=199.99)

    bad, reason = qgate.evaluate_payload("Please verify you are a human to continue browsing", price_value=199.99)

    assert ok is True

    assert bad is False and reason == "SILENT_SOFT_BLOCK_DETECTED"









def test_gate_d_boundary_empty_inputs() -> None:

    assert dataman_sampling_probabilities([]) == []

    assert HierarchicalRAGChunker().chunk_markdown("") == []









def test_gate_e_ast_anti_gaming_and_latency() -> None:

    chunker = HierarchicalRAGChunker(max_tokens=40)

    t0 = time.perf_counter()

    for _ in range(200):

        chunker.chunk_markdown(chr(10).join(["# H1", "## H2", "Paragraph text for RAG chunking benchmark."]))

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 15.0









def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
