"""Locked 5-Gate Verification Suite for TAB 88: DOM Element Visibility & Hit-Test Anti-Bot Trap Detector."""

from __future__ import annotations





from pathlib import Path

import time

import tracemalloc





from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.stealth.honeypot_guard import (

    DOMElementSnapshot,

    HoneypotIsolationGuard,

)









def test_honeypot_isolation_guard_detects_all_trap_vectors() -> None:

    guard = HoneypotIsolationGuard()





    safe_btn = DOMElementSnapshot(tag_name="a", href="https://example.com/products")

    verdict_safe = guard.evaluate_element(safe_btn)

    assert not verdict_safe.is_honeypot

    assert verdict_safe.risk_score == 0.0





    offscreen_trap = DOMElementSnapshot(

        tag_name="a",

        href="https://example.com/honeypot-trap",

        left=-9999.0,

        top=-9999.0,

        opacity=0.0,

    )

    verdict_trap = guard.evaluate_element(offscreen_trap)

    assert verdict_trap.is_honeypot

    assert "OFFSCREEN_NEGATIVE_COORDINATES" in verdict_trap.reasons

    assert "TRANSPARENT_OPACITY_TRAP" in verdict_trap.reasons

    assert "HONEYPOT_URL_SIGNATURE" in verdict_trap.reasons





    filtered = guard.filter_safe_elements([safe_btn, offscreen_trap])

    assert len(filtered) == 1

    assert filtered[0] == safe_btn

    assert "elementFromPoint" in guard.get_runtime_js_guard()









def test_gate_a_functional_happy_path() -> None:

    guard = HoneypotIsolationGuard()

    safe_btn = DOMElementSnapshot(tag_name="a", href="https://example.com/products")

    offscreen_trap = DOMElementSnapshot(

        tag_name="a",

        href="https://example.com/honeypot-trap",

        left=-9999.0,

        top=-9999.0,

        opacity=0.0,

    )

    assert guard.evaluate_element(safe_btn).is_honeypot is False

    verdict_trap = guard.evaluate_element(offscreen_trap)

    assert verdict_trap.is_honeypot is True

    assert "OFFSCREEN_NEGATIVE_COORDINATES" in verdict_trap.reasons

    assert guard.filter_safe_elements([safe_btn, offscreen_trap]) == [safe_btn]

    assert "elementFromPoint" in guard.get_runtime_js_guard()









def test_gate_b_edge_case_and_adversarial() -> None:

    guard = HoneypotIsolationGuard()

    zero_size = DOMElementSnapshot(tag_name="button", width=0.0, height=0.0)

    v_zero = guard.evaluate_element(zero_size)

    assert v_zero.is_honeypot

    assert "ZERO_OR_SUBPIXEL_DIMENSIONS" in v_zero.reasons





    display_none = DOMElementSnapshot(tag_name="div", display="none")

    v_disp = guard.evaluate_element(display_none)

    assert v_disp.is_honeypot

    assert "CSS_DISPLAY_NONE" in v_disp.reasons





    vis_hidden = DOMElementSnapshot(tag_name="span", visibility="hidden")

    v_vis = guard.evaluate_element(vis_hidden)

    assert v_vis.is_honeypot

    assert "CSS_VISIBILITY_HIDDEN" in v_vis.reasons









def test_gate_c_sota_mathematical_invariant() -> None:

    guard = HoneypotIsolationGuard()

    s0 = DOMElementSnapshot(tag_name="div")

    s1 = DOMElementSnapshot(tag_name="div", opacity=0.0)

    s2 = DOMElementSnapshot(tag_name="div", opacity=0.0, left=-500.0)

    v0 = guard.evaluate_element(s0)

    v1 = guard.evaluate_element(s1)

    v2 = guard.evaluate_element(s2)

    assert 0.0 <= v0.risk_score <= v1.risk_score <= v2.risk_score <= 1.0









def test_gate_d_latency_and_memory_leak_guard() -> None:

    guard = HoneypotIsolationGuard()

    node = DOMElementSnapshot(tag_name="a", href="https://example.com/test", width=100.0, height=20.0)

    tracemalloc.start()

    t0 = time.perf_counter()

    for _ in range(1000):

        _ = guard.evaluate_element(node)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    _, peak_bytes = tracemalloc.get_traced_memory()

    tracemalloc.stop()

    assert elapsed_ms < 150.0

    assert peak_bytes < 1_048_576









def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_directory(check_stubs=True)

    assert report["passed"] is True, f"AST/DAG violation: {report}"
