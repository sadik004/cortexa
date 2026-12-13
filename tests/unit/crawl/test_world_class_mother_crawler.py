from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.crawl.world_class_mother_crawler import (

    AdaptiveSchemaSynthesizer,

    UITraceTelemetryVerifier,

    WorldClassMotherCrawler,

)









def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    src_raw = Path("src/cortexa/crawl/world_class_mother_crawler.py").read_text(encoding="utf-8")

    report = gate.audit_source_text(

        src_raw,

        virtual_rel_path="crawl/world_class_mother_crawler.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['AdaptiveSchemaSynthesizer', 'Craw4LLMPriorityItem', 'UITraceTelemetryVerifier', 'WorldClassMotherCrawler']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/crawl/world_class_mother_crawler.py: {missing_syms}"









def test_gate_b_craw4llm_priority_ordering_math() -> None:

    crawler = WorldClassMotherCrawler()

    crawler.push_url("https://site.org/contact", "Contact Us", "gpu benchmark", parent_quality=0.2, depth=3)

    crawler.push_url("https://site.org/gpu-benchmark", "GPU Benchmark Results", "gpu benchmark", parent_quality=0.95, depth=1)

    top = crawler.pop_highest_priority()

    assert top is not None

    assert top.url == "https://site.org/gpu-benchmark"









def test_gate_c_zero_mock_autoschema_and_ui_trace_verifier() -> None:

    synth = AdaptiveSchemaSynthesizer()

    sample = "<div class='card'><span class='price'>$1,299.00</span></div>"

    assert synth.induce_rule_from_sample("price", sample, "$1,299.00") is True

    extracted = synth.extract_fast("<div class='card'><span class='price'>$899.00</span></div>")

    assert extracted["price"] == "$899.00"





    trace = UITraceTelemetryVerifier.verify_ui_trace(total_clicks=10, pre_move_clicks=10, scroll_events=8)

    assert trace["is_human_trace"] is True

    assert trace["teleport_click_ratio"] == 0.0









def test_gate_d_boundary_empty_frontier() -> None:

    crawler = WorldClassMotherCrawler()

    assert crawler.pop_highest_priority() is None









def test_gate_e_ast_anti_gaming_and_latency() -> None:

    crawler = WorldClassMotherCrawler()

    t0 = time.perf_counter()

    for i in range(500):

        crawler.push_url(f"https://s.org/p/{i}", "AI Research", "AI Research", 0.8, 1)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 15.0









def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
