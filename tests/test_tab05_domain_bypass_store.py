# File: E:\Cortexa\tests\test_tab05_domain_bypass_store.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.contracts.models import TransportTier
from cortexa.knowledge.domain_bypass_store import DomainBypassStore


def test_gate_a_persistence_and_ewma_rtt(tmp_path: Path) -> None:
    db = tmp_path / "kb.db"
    s1 = DomainBypassStore(db_path=db)
    r1 = s1.record_outcome("https://www.daraz.com.bd/p/1", TransportTier.T2_JA4_TLS, True, "cloudflare", rtt_ms=100.0)
    assert r1.domain == "www.daraz.com.bd"
    assert r1.success_count == 1
    assert r1.ewma_rtt_ms == 100.0

    s2 = DomainBypassStore(db_path=db)
    r2 = s2.record_outcome("https://www.daraz.com.bd/p/2", TransportTier.T2_JA4_TLS, True, "cloudflare", rtt_ms=200.0)
    assert r2.success_count == 2
    assert r2.ewma_rtt_ms == 120.0


def test_gate_b_tier_escalation_ladder_on_failure(tmp_path: Path) -> None:
    store = DomainBypassStore(db_path=tmp_path / "esc.db")
    r1 = store.record_outcome("https://protected.io:8443/path", TransportTier.T1_HTTP, success=False, waf_vendor="datadome")
    assert r1.domain == "protected.io"
    assert r1.fail_count == 1
    assert r1.winning_tier == TransportTier.T2_JA4_TLS

    r2 = store.record_outcome("https://protected.io/path", TransportTier.T2_JA4_TLS, success=False, waf_vendor="datadome")
    assert r2.fail_count == 2
    assert r2.winning_tier == TransportTier.T3_STEALTH_BROWSER


def test_gate_c_unknown_and_empty_domain_handling(tmp_path: Path) -> None:
    store = DomainBypassStore(db_path=tmp_path / "empty.db")
    assert store.get_recipe("https://never-seen.org") is None
    assert store.get_recipe("") is None


def test_gate_d_latency_budget(tmp_path: Path) -> None:
    store = DomainBypassStore(db_path=tmp_path / "fast.db")
    store.record_outcome("https://example.com", TransportTier.T1_HTTP, True)
    t0 = time.perf_counter()
    rec = store.get_recipe("https://example.com/page")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert rec is not None and elapsed_ms < 15.0


def test_gate_e_ast_and_stub_gate() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

