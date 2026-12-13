from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.runtime.captcha_loop_breaker import (

    CAPTCHAInfiniteLoopBreaker,

    LoopReport,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/runtime/captcha_loop_breaker.py").read_text(encoding="utf-8"),

        virtual_rel_path="runtime/captcha_loop_breaker.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/runtime/captcha_loop_breaker.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['CAPTCHAInfiniteLoopBreaker', 'LoopReport', 'StatefulEvasionTracker']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/runtime/captcha_loop_breaker.py: {missing_syms}"





def test_gate_b_markov_cycle_and_bayesian_trust_math() -> None:

    breaker = CAPTCHAInfiniteLoopBreaker(trust_decay_gamma=0.5, min_trust=0.15)

    r = None

    for _ in range(5):

        r = breaker.record_hop("https://site.com/cf")

    assert r is not None

    assert r.current_trust_score < 0.15

    assert r.should_rotate_proxy is True





def test_gate_c_zero_mock_clean_navigation_path() -> None:

    breaker = CAPTCHAInfiniteLoopBreaker()

    r1 = breaker.record_hop("https://site.com/home")

    r2 = breaker.record_hop("https://site.com/search")

    r3 = breaker.record_hop("https://site.com/item/1")

    assert r1.is_loop_detected is False

    assert r2.is_loop_detected is False

    assert r3.is_loop_detected is False

    assert r3.should_rotate_proxy is False





def test_gate_d_boundary_3_cycle_detection() -> None:

    breaker = CAPTCHAInfiniteLoopBreaker()

    hops = ["A", "B", "C", "A", "B", "C"]

    res = [breaker.record_hop(h) for h in hops]

    assert res[-1].is_loop_detected is True

    assert res[-1].cycle_length == 3





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    breaker = CAPTCHAInfiniteLoopBreaker()

    t0 = time.perf_counter()

    for i in range(500):

        breaker.record_hop(f"https://site.com/page_{i % 10}")

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 10.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
