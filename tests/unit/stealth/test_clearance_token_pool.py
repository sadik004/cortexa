"""Locked 5-Gate Verification Suite for TAB 100: Pre-Warmed Session Clearance Token Pool."""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.clearance_token_pool import (
    ClearanceTokenPool,
    PooledClearanceToken,
)


def test_clearance_token_pool_load_balancing_and_strike_eviction() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 11 specification document."""
    pool = ClearanceTokenPool(max_strikes=2)
    pool.add_token(
        PooledClearanceToken(
            token_id="tok_a",
            domain="example.com",
            cookies={"cf_clearance": "a1"},
            user_agent="UA1",
            proxy_url="http://p1:8080",
            created_at=100.0,
            ttl_seconds=600.0,
        )
    )
    pool.add_token(
        PooledClearanceToken(
            token_id="tok_b",
            domain="example.com",
            cookies={"cf_clearance": "b2"},
            user_agent="UA2",
            proxy_url="http://p2:8080",
            created_at=105.0,
            ttl_seconds=600.0,
        )
    )

    t1 = pool.acquire_token("example.com", now=200.0)
    t2 = pool.acquire_token("example.com", now=201.0)
    assert t1 is not None and t2 is not None
    assert {t1.token_id, t2.token_id} == {"tok_a", "tok_b"}

    pool.report_feedback("example.com", "tok_a", challenged=True)
    pool.report_feedback("example.com", "tok_a", challenged=True)

    t3 = pool.acquire_token("example.com", now=205.0)
    assert t3 is not None
    assert t3.token_id == "tok_b"

    expired = pool.acquire_token("example.com", now=900.0)
    assert expired is None


def test_gate_a_token_dataclass_and_immutability_invariants() -> None:
    token = PooledClearanceToken(
        token_id="tok_spec",
        domain="Target.com",
        cookies={"__cf_bm": "val123"},
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        proxy_url="http://res_proxy:8000",
        ja4_profile="chrome_131_win11",
        created_at=1000.0,
        ttl_seconds=1800.0,
    )
    assert token.is_expired(2000.0) is False
    assert token.is_expired(2800.0) is True
    assert token.burn_strikes == 0
    assert token.use_count == 0


def test_gate_b_least_recently_used_use_count_fair_distribution() -> None:
    pool = ClearanceTokenPool(max_strikes=3)
    for i in range(3):
        pool.add_token(
            PooledClearanceToken(
                token_id=f"token_{i}",
                domain="balance.io",
                cookies={"session": str(i)},
                user_agent=f"UA_{i}",
                proxy_url=f"http://proxy{i}:3128",
                created_at=100.0 + i,
                ttl_seconds=3600.0,
            )
        )

    # Acquire 6 times: each of the 3 tokens should be chosen exactly twice
    counts = {"token_0": 0, "token_1": 0, "token_2": 0}
    for _ in range(6):
        tok = pool.acquire_token("balance.io", now=150.0)
        assert tok is not None
        counts[tok.token_id] += 1

    assert counts == {"token_0": 2, "token_1": 2, "token_2": 2}


def test_gate_c_ttl_expiration_and_multi_domain_isolation() -> None:
    pool = ClearanceTokenPool(max_strikes=2)
    pool.add_token(
        PooledClearanceToken(
            token_id="dom_a_tok",
            domain="domainA.com",
            cookies={"key": "valA"},
            user_agent="UA_A",
            proxy_url="http://pA",
            created_at=500.0,
            ttl_seconds=100.0,
        )
    )
    pool.add_token(
        PooledClearanceToken(
            token_id="dom_b_tok",
            domain="domainB.com",
            cookies={"key": "valB"},
            user_agent="UA_B",
            proxy_url="http://pB",
            created_at=500.0,
            ttl_seconds=500.0,
        )
    )

    # Case insensitive domain lookup
    tok_a = pool.acquire_token("DOMAINA.COM", now=550.0)
    assert tok_a is not None
    assert tok_a.token_id == "dom_a_tok"

    # Query for non-existent domain returns None
    assert pool.acquire_token("domainC.com", now=550.0) is None

    # After t=650, dom_a is expired, but dom_b is still valid
    assert pool.acquire_token("domainA.com", now=650.0) is None
    tok_b = pool.acquire_token("domainB.com", now=650.0)
    assert tok_b is not None
    assert tok_b.token_id == "dom_b_tok"


def test_gate_d_latency_and_memory_leak_guard() -> None:
    pool = ClearanceTokenPool(max_strikes=2)
    for i in range(50):
        pool.add_token(
            PooledClearanceToken(
                token_id=f"t_{i}",
                domain=f"site{i % 5}.com",
                cookies={"c": "v"},
                user_agent="UA",
                proxy_url="http://p",
                created_at=0.0,
                ttl_seconds=1000.0,
            )
        )

    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        _ = pool.acquire_token("site1.com", now=10.0)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert elapsed_ms < 150.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
