"""Locked 5-Gate Verification Suite for TAB 110: Cross-Origin OOPIF CDP Target.setAutoAttach Bridge."""

from __future__ import annotations





from pathlib import Path

import time

import tracemalloc





from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.runtime.oopif_frame_bridge import (

    CDPCommandEnvelope,

    OOPIFFrameBridge,

    UnifiedSubframeTarget,

)









def test_oopif_frame_bridge_builds_zero_leak_cdp_sequence() -> None:

    """Verbatim Section 7 canonical test function."""

    bridge = OOPIFFrameBridge()

    attach_cmd = bridge.build_auto_attach_command()

    assert attach_cmd.method == "Target.setAutoAttach"

    assert attach_cmd.params["waitForDebuggerOnStart"] is True

    assert attach_cmd.params["flatten"] is True





    seq = bridge.build_subframe_bootstrap_sequence("sess_iframe_1", "window.__stealth=1;")

    methods = [c.method for c in seq]

    assert methods == [

        "Page.enable",

        "Page.addScriptToEvaluateOnNewDocument",

        "Runtime.runIfWaitingForDebugger",

    ]

    assert "Runtime.enable" not in methods









def test_gate_a_canonical_section_7_extended() -> None:

    bridge = OOPIFFrameBridge()

    attach_cmd = bridge.build_auto_attach_command()

    assert attach_cmd.method == "Target.setAutoAttach"

    assert attach_cmd.params["waitForDebuggerOnStart"] is True

    seq = bridge.build_subframe_bootstrap_sequence("sess_iframe_1", "window.__stealth=1;")

    methods = [c.method for c in seq]

    assert methods == ["Page.enable", "Page.addScriptToEvaluateOnNewDocument", "Runtime.runIfWaitingForDebugger"]

    assert "Runtime.enable" not in methods









def test_gate_b_session_id_and_script_propagation() -> None:

    bridge = OOPIFFrameBridge()

    seq = bridge.build_subframe_bootstrap_sequence("target_99", "navigator.webdriver=false;")

    assert all(isinstance(c, CDPCommandEnvelope) for c in seq)

    assert all(c.session_id == "target_99" for c in seq)

    assert seq[1].params["source"] == "navigator.webdriver=false;"

    assert seq[1].params["runImmediately"] is True









def test_gate_c_target_filter_completeness() -> None:

    bridge = OOPIFFrameBridge()

    cmd = bridge.build_auto_attach_command()

    types = [f["type"] for f in cmd.params["filter"]]

    assert types == ["iframe", "page", "worker"]

    assert all(f["exclude"] is False for f in cmd.params["filter"])





def test_gate_c2_unify_subframe_inventory() -> None:

    bridge = OOPIFFrameBridge()

    cdp_targets = [

        {"targetId": "target_cdp_1", "type": "iframe", "url": "https://js.stripe.com/v3/elements.html", "sessionId": "sess_cdp_1"}

    ]

    dom_frames = [

        {"url": "https://docs.stripe.com/payments/elements", "name": "main"},

        {"url": "https://js.stripe.com/v3/elements.html", "name": "duplicate_cdp_frame"},

        {"url": "https://m.stripe.network/inner.html", "name": "stripe_network_frame"},

    ]

    unified = bridge.unify_subframe_inventory(

        cdp_targets=cdp_targets,

        page_frames=dom_frames,

        main_origin="https://docs.stripe.com",

    )

    assert len(unified) == 2

    assert unified[0].target_id == "target_cdp_1"

    assert unified[0].is_cross_origin is True

    assert unified[0].session_id == "sess_cdp_1"

    assert unified[1].target_id == "frame_stripe_network_frame"

    assert unified[1].is_cross_origin is True

    assert unified[1].target_type == "in_process_iframe"









def test_gate_d_latency_and_memory_leak_guard() -> None:

    bridge = OOPIFFrameBridge()

    tracemalloc.start()

    t0 = time.perf_counter()

    for i in range(500):

        _ = bridge.build_auto_attach_command()

        _ = bridge.build_subframe_bootstrap_sequence(f"s_{i}", "window.x=1;")

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    _, peak_bytes = tracemalloc.get_traced_memory()

    tracemalloc.stop()

    assert elapsed_ms < 150.0

    assert peak_bytes < 524_288









def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_directory(check_stubs=True)

    assert report["passed"] is True, f"AST/DAG violation: {report}"
