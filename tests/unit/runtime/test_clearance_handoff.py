"""Locked 5-Gate Verification Suite for TAB 92: Clearance Handoff Bridge.

Verifies Browser-to-HTTP Clearance Lease Promotion Bridge and Human-in-the-Loop Escalation Ticket Manager.
"""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc

import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.runtime.clearance_handoff import (
    ClearanceHandoffBridge,
    ClearanceLease,
    HandoffTicket,
    _normalize_domain,
)


def test_clearance_lease_promotion_expiry_and_human_handoff() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 10 specification document."""
    bridge = ClearanceHandoffBridge()

    ticket = bridge.create_handoff_ticket(
        "https://Protected.Example.com/data", reason="turnstile_loop"
    )
    assert ticket.status == "PENDING_HUMAN_OPERATOR"
    assert ticket.domain == "protected.example.com"

    lease = bridge.resolve_handoff_ticket(
        ticket.ticket_id,
        solved_cookies={"cf_clearance": "xyz987", "session": "abc"},
        user_agent="Mozilla/5.0 Chrome/131.0",
        proxy_url="http://proxy1:8080",
        now=1000.0,
    )
    assert ticket.status == "RESOLVED"
    assert lease.domain == "protected.example.com"

    fetched = bridge.get_valid_lease("https://protected.example.com/page2", now=1500.0)
    assert fetched is not None
    assert fetched.reuse_count == 1
    hdrs = fetched.to_http_headers()
    assert "cf_clearance=xyz987" in hdrs["Cookie"]

    expired = bridge.get_valid_lease("https://protected.example.com/page3", now=3000.0)
    assert expired is None


def test_gate_a_functional_happy_path() -> None:
    """Gate A: Validates end-to-end clearance promotion, ticket lifecycle, and HTTP headers."""
    bridge = ClearanceHandoffBridge()

    ticket = bridge.create_handoff_ticket(
        "https://Protected.Example.com/data", reason="turnstile_loop"
    )
    assert ticket.status == "PENDING_HUMAN_OPERATOR"
    assert ticket.domain == "protected.example.com"
    assert ticket.reason == "turnstile_loop"

    lease = bridge.resolve_handoff_ticket(
        ticket.ticket_id,
        solved_cookies={"cf_clearance": "xyz987", "session": "abc"},
        user_agent="Mozilla/5.0 Chrome/131.0",
        proxy_url="http://proxy1:8080",
        now=1000.0,
    )
    assert ticket.status == "RESOLVED"
    assert lease.domain == "protected.example.com"
    assert lease.proxy_url == "http://proxy1:8080"
    assert lease.acquired_at == 1000.0

    fetched = bridge.get_valid_lease("https://protected.example.com/page2", now=1500.0)
    assert fetched is not None
    assert fetched.reuse_count == 1
    hdrs = fetched.to_http_headers()
    assert "cf_clearance=xyz987" in hdrs["Cookie"]
    assert "session=abc" in hdrs["Cookie"]
    assert hdrs["User-Agent"] == "Mozilla/5.0 Chrome/131.0"
    assert "Sec-CH-UA" in hdrs

    # Direct lease promotion happy path
    direct_lease = bridge.promote_lease(
        url_or_domain="https://api.direct.com/v1",
        cookies={"auth": "bearer_123"},
        user_agent="CustomAgent/1.0",
        now=500.0,
    )
    assert direct_lease.domain == "api.direct.com"
    fetched_direct = bridge.get_valid_lease("api.direct.com", now=600.0)
    assert fetched_direct is not None
    assert fetched_direct.cookies["auth"] == "bearer_123"


def test_gate_b_edge_case_and_adversarial() -> None:
    """Gate B: Tests expiration handling, unknown tickets, missing leases, and domain variations."""
    bridge = ClearanceHandoffBridge()

    # Expired lease test
    bridge.promote_lease(
        "https://expire.me.com",
        {"cf_clearance": "old"},
        "UA",
        now=1000.0,
        ttl_seconds=300.0,
    )
    # Valid before 1300
    assert bridge.get_valid_lease("expire.me.com", now=1299.0) is not None
    # Expired at or after 1300 -> returns None and purges
    expired = bridge.get_valid_lease("https://expire.me.com/path", now=1300.0)
    assert expired is None
    # Subsequent lookup is still None (purged)
    assert bridge.get_valid_lease("expire.me.com", now=1301.0) is None

    # Resolving unknown ticket raises KeyError
    with pytest.raises(KeyError, match="Unknown handoff ticket: non_existent_ticket"):
        bridge.resolve_handoff_ticket("non_existent_ticket", {}, "UA")

    # Non-existent domain lookup returns None
    assert bridge.get_valid_lease("https://completely-unknown.org") is None

    # Invalidate lease
    bridge.promote_lease("https://revoke.com", {"k": "v"}, "UA", now=100.0)
    assert bridge.get_valid_lease("revoke.com", now=101.0) is not None
    bridge.invalidate_lease("https://revoke.com")
    assert bridge.get_valid_lease("revoke.com", now=102.0) is None


def test_gate_c_sota_mathematical_invariant() -> None:
    """Gate C: Verifies domain normalization invariants and monotonic lease reuse counts."""
    bridge = ClearanceHandoffBridge()

    # Invariant 1: Domain normalization consistency
    cases = [
        ("https://Sub.Example.com:443/path/to/resource?arg=1#frag", "sub.example.com"),
        ("http://API.TARGET.ORG:8080/v1", "api.target.org"),
        ("login.service.cloud:443", "login.service.cloud"),
        ("my-host.internal/api/keys", "my-host.internal"),
    ]
    for raw_url, expected in cases:
        assert _normalize_domain(raw_url) == expected

    # Invariant 2: Monotonic reuse count
    bridge.promote_lease("https://stats.io", {"tok": "1"}, "UA", now=0.0, ttl_seconds=1000.0)
    for expected_count in range(1, 51):
        lease = bridge.get_valid_lease("https://stats.io/endpoint", now=10.0)
        assert lease is not None
        assert lease.reuse_count == expected_count

    # Invariant 3: TTL boundary condition
    lease = ClearanceLease(
        domain="boundary.org",
        cookies={"c": "1"},
        user_agent="UA",
        acquired_at=500.0,
        ttl_seconds=100.0,
    )
    assert lease.is_expired(599.999) is False
    assert lease.is_expired(600.0) is True
    assert lease.is_expired(600.001) is True


def test_gate_d_latency_and_memory_leak_guard() -> None:
    """Gate D: Enforces sub-millisecond per-operation latency and strict heap bounding."""
    bridge = ClearanceHandoffBridge()

    tracemalloc.start()
    snapshot_before = tracemalloc.take_snapshot()
    start_time = time.perf_counter()

    for i in range(1000):
        t = bridge.create_handoff_ticket(f"https://domain{i}.com/check", reason="captcha")
        bridge.resolve_handoff_ticket(
            t.ticket_id,
            solved_cookies={"cf": f"val_{i}"},
            user_agent="UA",
            now=1000.0,
        )
        l = bridge.get_valid_lease(f"https://domain{i}.com/api", now=1010.0)
        assert l is not None
        _ = l.to_http_headers()

    elapsed = time.perf_counter() - start_time
    snapshot_after = tracemalloc.take_snapshot()
    tracemalloc.stop()

    # 1000 cycles (create, resolve, fetch, headers) must execute in under 200ms
    assert elapsed < 0.20, f"Execution too slow: {elapsed:.4f}s >= 0.20s"

    stats = snapshot_after.compare_to(snapshot_before, "lineno")
    net_allocated = sum(s.size_diff for s in stats if s.size_diff > 0)
    # 1000 entries must consume less than 1.5MB heap
    assert net_allocated < 1_500_000, f"Excess memory usage: {net_allocated} bytes"


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    """Gate E: Validates AST hygiene, zero stubs, zero forbidden mock usage across codebase."""
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
