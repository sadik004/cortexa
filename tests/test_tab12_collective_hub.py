# File: E:\Cortexa\tests\test_tab12_collective_hub.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.contracts.models import TransportTier
from cortexa.knowledge.collective_hub import CollectiveKnowledgeHub


def test_gate_a_end_to_end_zero_token_preflight_lookup(tmp_path: Path) -> None:
    hub = CollectiveKnowledgeHub(db_path=tmp_path / "hub.db")
    hub.bypass_store.record_outcome("https://shop.com/p/1", TransportTier.T2_JA4_TLS, True, "cloudflare")
    hub.clearance_vault.commit_lease("https://shop.com", {"cf_clearance": "tok_1"}, "Mozilla/5.0")
    hub.playbook_store.save_playbook(
        domain="shop.com",
        url_pattern=r"^https://shop\.com/p/.*",
        field_selectors={"title": "h1.name"},
    )

    plan = hub.preflight_lookup("https://shop.com/p/99")
    assert plan["known_domain"] is True
    assert plan["recommended_tier"] == "T2_JA4_TLS"
    assert plan["zero_token_ready"] is True
    assert "cf_clearance=tok_1" in plan["clearance_headers"]["Cookie"]


def test_gate_b_cold_domain_defaults_to_t1_http(tmp_path: Path) -> None:
    hub = CollectiveKnowledgeHub(db_path=tmp_path / "cold.db")
    plan = hub.preflight_lookup("https://brand-new-site.org/index")
    assert plan["known_domain"] is False
    assert plan["recommended_tier"] == "T1_HTTP"
    assert plan["zero_token_ready"] is False
    assert plan["clearance_headers"] == {}


def test_gate_c_sub_engines_initialized(tmp_path: Path) -> None:
    hub = CollectiveKnowledgeHub(db_path=tmp_path / "sub.db")
    assert hub.shield_classifier is not None
    assert hub.dom_graph is not None
    assert hub.api_compiler is not None
    assert hub.macro_store is not None


def test_gate_d_preflight_latency_budget(tmp_path: Path) -> None:
    hub = CollectiveKnowledgeHub(db_path=tmp_path / "fast.db")
    t0 = time.perf_counter()
    hub.preflight_lookup("https://fast.com/item")
    assert (time.perf_counter() - t0) * 1000.0 < 20.0


def test_gate_e_full_group1_architecture_audit() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

