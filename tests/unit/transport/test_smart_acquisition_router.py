from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.transport.smart_acquisition_router import SmartAcquisitionRouter





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/transport/smart_acquisition_router.py").read_text(encoding="utf-8"),

        virtual_rel_path="transport/smart_acquisition_router.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/transport/smart_acquisition_router.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['OSNetworkStackSpoofer', 'RoutingDecision', 'SmartAcquisitionRouter', 'StrictContextManager']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/transport/smart_acquisition_router.py: {missing_syms}"





def test_gate_b_routing_decision_rules() -> None:

    router = SmartAcquisitionRouter()

    r1 = router.evaluate_response(200, "<html><h1>Item</h1></html>", "https://s.com")

    assert r1.tier == "TIER_0_JA4_FAST"

    r2 = router.evaluate_response(429, "Rate limited", "https://s.com")

    assert r2.tier == "TIER_3_HEAVY_BROWSER"





def test_gate_c_zero_mock_heuristic() -> None:

    router = SmartAcquisitionRouter()

    dec = router.evaluate_url("https://s.com/data/feed.xml")

    assert dec.tier == "TIER_0_JA4_FAST"





def test_gate_d_boundary_datadome_interstitial() -> None:

    router = SmartAcquisitionRouter()

    body = "Please solve captcha to continue (datadome.js)"

    dec = router.evaluate_response(200, body, "https://s.com")

    assert dec.tier == "TIER_3_HEAVY_BROWSER"





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    router = SmartAcquisitionRouter()

    t0 = time.perf_counter()

    for _ in range(1000):

        router.evaluate_response(200, "Clean body", "https://s.com")

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 5.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
