"""Locked 5-Gate Verification Suite for TAB 99: Browser Profile Trust Aging & Cookie Warm-Up Engine."""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.cookie_warmer import (
    CookieWarmupScheduler,
    ProfileTrustStatus,
    WarmupHop,
)


def test_cookie_warmup_plan_and_trust_maturity() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 11 specification document."""
    sched = CookieWarmupScheduler(seed=77)
    plan = sched.build_warmup_plan("https://shop.example.com/electronics/laptops?page=2")
    assert len(plan) == 3
    assert plan[0].url == "https://shop.example.com/"
    assert plan[0].referer == ""
    assert plan[1].url == "https://shop.example.com/electronics/"
    assert plan[1].referer == "https://shop.example.com/"
    assert plan[2].referer == "https://shop.example.com/electronics/"

    cold = sched.evaluate_trust("p1", organic_hops=0, cookie_age_seconds=0.0)
    assert cold.is_warmed is False
    assert cold.trust_score == 0.25

    warm = sched.evaluate_trust("p1", organic_hops=3, cookie_age_seconds=240.0)
    assert warm.is_warmed is True
    assert warm.trust_score >= 0.75


def test_gate_a_profile_trust_maturity_curve_invariants() -> None:
    sched = CookieWarmupScheduler()
    # T_trust formula: min(1.0, 0.25 + 0.15 * hops + 0.30 * min(1.0, age / 300.0))
    # 0 hops, 0 age -> 0.25
    s0 = sched.evaluate_trust("prof_a", 0, 0.0)
    assert s0.trust_score == 0.25
    assert s0.is_warmed is False

    # 1 hop, 300 age -> 0.25 + 0.15 + 0.30 = 0.70 (< 0.75, hops < 2 -> is_warmed False)
    s1 = sched.evaluate_trust("prof_a", 1, 300.0)
    assert s1.trust_score == 0.70
    assert s1.is_warmed is False

    # 2 hops, 150 age -> 0.25 + 0.30 + 0.15 = 0.70 (< 0.75 -> False)
    s2 = sched.evaluate_trust("prof_a", 2, 150.0)
    assert s2.trust_score == 0.70
    assert s2.is_warmed is False

    # 2 hops, 300 age -> 0.25 + 0.30 + 0.30 = 0.85 (>= 0.75 and hops >= 2 -> True)
    s3 = sched.evaluate_trust("prof_a", 2, 300.0)
    assert s3.trust_score == 0.85
    assert s3.is_warmed is True

    # Saturation at 1.0
    s_max = sched.evaluate_trust("prof_a", 10, 1000.0)
    assert s_max.trust_score == 1.0
    assert s_max.is_warmed is True


def test_gate_b_organic_referer_chain_integrity() -> None:
    sched = CookieWarmupScheduler(seed=123)
    # Target without nested subpaths -> should fallback to /about
    plan_simple = sched.build_warmup_plan("https://target.com/products")
    assert len(plan_simple) == 3
    assert plan_simple[0].url == "https://target.com/"
    assert plan_simple[0].referer == ""
    assert plan_simple[1].url == "https://target.com/about"
    assert plan_simple[1].referer == "https://target.com/"
    assert plan_simple[2].url == "https://target.com/products"
    assert plan_simple[2].referer == "https://target.com/about"

    # Dwell intervals strictly between 1400ms and 3200ms
    for hop in plan_simple:
        assert isinstance(hop, WarmupHop)
        assert 1400.0 <= hop.dwell_ms <= 3200.0


def test_gate_c_boundary_conditions_and_zero_hops_cold() -> None:
    sched = CookieWarmupScheduler()
    # Negative inputs clamped safely
    neg = sched.evaluate_trust("p_neg", -5, -100.0)
    assert neg.organic_hops == 0
    assert neg.cookie_age_seconds == 0.0
    assert neg.trust_score == 0.25
    assert neg.is_warmed is False

    # Deep URL path parsing
    plan = sched.build_warmup_plan("https://api.domain.co.uk/v1/category/items/item123?sort=desc#top")
    assert plan[0].url == "https://api.domain.co.uk/"
    assert plan[1].url == "https://api.domain.co.uk/v1/"
    assert plan[2].url == "https://api.domain.co.uk/v1/category/items/item123?sort=desc#top"


def test_gate_d_latency_and_memory_leak_guard() -> None:
    sched = CookieWarmupScheduler()
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(500):
        _ = sched.build_warmup_plan(f"https://site{i}.org/catalog/item/{i}")
        _ = sched.evaluate_trust(f"p_{i}", organic_hops=i % 5, cookie_age_seconds=float(i * 10))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert elapsed_ms < 150.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
