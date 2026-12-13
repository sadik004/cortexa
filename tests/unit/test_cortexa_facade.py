from __future__ import annotations





import ast

import hashlib

import asyncio

import time

from pathlib import Path

from pydantic import BaseModel

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.cortexa_facade import (

    BP,

    Cortexa,

    PowerPlayOrchestrator,

    ScrapeOptions,

    ScrapeResult,

    Veil,

)









class SampleProductSchema(BaseModel):

    url: str

    content: str

    valid_entropy: bool









def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    src_raw = Path("src/cortexa/cortexa_facade.py").read_text(encoding="utf-8")

    report = gate.audit_source_text(

        src_raw,

        virtual_rel_path="cortexa_facade.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert len(list(ast.walk(ast.parse(src_raw)))) >= 3779, "AST node floor violation: expected >= 3779 AST nodes for unabridged module!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['AINamespace', 'Cortexa', 'InfrastructureNamespace', 'IntelligenceNamespace', 'MiningNamespace', 'NetworkNamespace', 'ObservabilityNamespace', 'PowerPlayOrchestrator', 'ScrapeOptions', 'ScrapeResult', 'SecurityNamespace', 'WebNamespace']) - defined_names

    assert not missing_syms, f"Unabridged behavioral_playwright symbols missing from src/cortexa/cortexa_facade.py: {missing_syms}"









def test_gate_b_end_to_end_facade_orchestration_and_bp_namespaces(tmp_path: Path) -> None:

    async def _run() -> None:

        async with Cortexa() as cx:

            assert cx.booted is True

            res = await cx.scrape(

                url="https://api.example.com/v1/items",

                schema=SampleProductSchema,

                options=ScrapeOptions(stealth_enabled=True),

            )

            assert isinstance(res, ScrapeResult)

            assert res.status_code == 200

            assert res.tier_used == "TIER_0_JA4_FAST"

            assert res.entropy_score > 2.5





            # Verify BP.web SQLite WAL session persistence & recovery

            crawl_db = str(tmp_path / "crawl_state.db")

            cx.web.save_crawl_state(crawl_db, "https://example.com/p1", status="pending", depth=1)

            cx.web.save_crawl_state(crawl_db, "https://example.com/p2", status="completed", depth=1)

            recovered = cx.web.recover_crawl_session(crawl_db)

            assert recovered == ["https://example.com/p1"]





            # Verify BP.infrastructure SQLite WAL priority queue

            task_db = str(tmp_path / "bp_tasks.db")

            t_low = cx.infrastructure.push_task(task_db, "https://example.com/low", "scrape", priority=1)

            t_high = cx.infrastructure.push_task(task_db, "https://example.com/high", "scrape", priority=10)

            popped = cx.infrastructure.pop_task(task_db)

            assert popped is not None and popped["id"] == t_high

            cx.infrastructure.complete_task(task_db, t_high)

            cx.infrastructure.fail_task(task_db, t_low, max_retries=2)





            # Verify BP.observability trace & QA report

            obs_db = str(tmp_path / "bp_metrics.db")

            cx.observability.start_trace("tr-1", "https://example.com", obs_db)

            cx.observability.log_execution(obs_db, "tr-1", "https://example.com", "scrape", 42, "success")

            cx.observability.end_trace("tr-1", "https://example.com", obs_db)

            qa = cx.observability.generate_qa_report(obs_db)

            assert qa["total_executed_ops"] == 1 and qa["success_rate_pct"] == 100.0

        assert cx.booted is False





    asyncio.run(_run())









def test_gate_c_zero_mock_ai_rerank_intelligence_and_powerplay() -> None:

    cx = BP()

    assert Veil is Cortexa

    # Multilingual UTF-8 & Bengali TF-IDF Cosine Similarity Re-ranking

    docs = [

        "সাধারণ রোবট স্ক্রিপ্টের মাউস মুভমেন্ট সরলরেখা মেনে চলে",

        "কর্টেক্সা নিউরো-মাসকুলার ট্রেমর এবং ডিপ ক্রলিং ইঞ্জিন",

        "Python SQLite WAL transaction concurrency guide",

    ]

    ranked = cx.ai.re_rank("কর্টেক্সা ট্রেমর ডিপ ক্রলিং", docs)

    assert len(ranked) == 3

    assert ranked[0]["rank"] == 1

    assert "কর্টেক্সা" in ranked[0]["document"]





    # Intelligence namespace checks

    shields = cx.intelligence.detect_bot_shields("<html><script src='https://challenges.cloudflare.com/turnstile'></script></html>")

    assert shields["shield_detected"] is True and "cloudflare" in shields["detected_vendors"]

    exhaustion = cx.intelligence.forecast_resource_exhaustion([20.0, 40.0, 60.0])

    assert exhaustion["trend"] == "increasing" and exhaustion["predicted_exhaustion_in_ops"] == 2.0





    # PowerPlay bound methods

    pts = cx.powerplay.generate_mouse_trajectory((0.0, 0.0), (300.0, 200.0), steps=20)

    assert len(pts) == 20

    ks = cx.powerplay.generate_keystroke_sequence("cortexa")

    assert len(ks) >= 14









def test_gate_d_boundary_empty_rerank_and_exhaustion_safety() -> None:

    cx = Cortexa()

    assert cx.ai.re_rank("query", []) == []

    assert cx.intelligence.forecast_resource_exhaustion([50.0])["trend"] == "stable"

    assert isinstance(cx.powerplay, PowerPlayOrchestrator)









def test_gate_e_ast_anti_gaming_and_latency() -> None:

    cx = Cortexa()

    t0 = time.perf_counter()

    res = asyncio.run(cx.scrape("https://fast.example.org/data"))

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert res.status_code == 200

    assert elapsed_ms < 25.0









def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
