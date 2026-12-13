from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.runtime.resilience_subsystem import (

    DistributedIdempotencyQueue,

    DomainSessionAffinityRouter,

    SystemicErrorTaxonomy,

)





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/runtime/resilience_subsystem.py").read_text(encoding="utf-8"),

        virtual_rel_path="runtime/resilience_subsystem.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/runtime/resilience_subsystem.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['DistributedIdempotencyQueue', 'DomainSessionAffinityRouter', 'QueuedTaskItem', 'SystemicErrorTaxonomy']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/runtime/resilience_subsystem.py: {missing_syms}"





def test_gate_b_idempotency_and_priority_ordering() -> None:

    q = DistributedIdempotencyQueue()

    t_low = q.enqueue("https://shop.com/p/1", {"op": "scrape"}, priority=10)

    t_dup = q.enqueue("https://shop.com/p/1", {"op": "scrape"}, priority=1)

    t_high = q.enqueue("https://shop.com/p/2", {"op": "scrape"}, priority=1)

    assert t_low is not None

    assert t_dup is None

    assert t_high is not None

    first_out = q.dequeue()

    assert first_out is not None and first_out.url == "https://shop.com/p/2"





def test_gate_c_zero_mock_domain_affinity_and_taxonomy() -> None:

    router = DomainSessionAffinityRouter(["w1", "w2", "w3"])

    w_a1 = router.resolve_worker_for_url("https://api.stripe.com/v1/charges")

    w_a2 = router.resolve_worker_for_url("https://api.stripe.com/v1/customers")

    assert w_a1 == w_a2

    assert SystemicErrorTaxonomy.classify_error(429, "Too Many Requests") == "RATE_LIMIT_429"

    assert SystemicErrorTaxonomy.classify_error(403, "cf-turnstile challenge") == "WAF_CHALLENGE"





def test_gate_d_boundary_empty_dequeue_and_recovery() -> None:

    q = DistributedIdempotencyQueue()

    assert q.dequeue() is None

    plan = q.build_recovery_plan(503, "Connection reset by peer", "w1")

    assert plan["recovered"] is True

    assert plan["category"] == "TRANSIENT_NETWORK"





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    q = DistributedIdempotencyQueue()

    t0 = time.perf_counter()

    for i in range(500):

        q.enqueue(f"https://example.com/item/{i}", priority=i % 5)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 15.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
