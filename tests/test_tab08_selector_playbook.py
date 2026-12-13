# File: E:\Cortexa\tests\test_tab08_selector_playbook.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.knowledge.selector_playbook import SelectorPlaybookStore


def test_gate_a_save_match_and_zero_token_extract(tmp_path: Path) -> None:
    store = SelectorPlaybookStore(db_path=tmp_path / "pb.db")
    store.save_playbook(
        domain="shop.example.com",
        url_pattern=r"^https://shop\.example\.com/p/.*",
        field_selectors={"title": "h1.prod-title", "price": "span#final-price"},
    )
    html = "<html><body><h1 class='prod-title'>MacBook M3 Max</h1><span id='final-price'>$3499</span></body></html>"
    data = store.extract_zero_token("https://shop.example.com/p/macbook", html)
    assert data is not None
    assert data["title"] == "MacBook M3 Max"
    assert data["price"] == "$3499"
    assert data["_zero_token_replay"] is True


def test_gate_b_selector_healing_updates_playbook_permanently(tmp_path: Path) -> None:
    store = SelectorPlaybookStore(db_path=tmp_path / "heal.db")
    store.save_playbook(
        domain="news.com",
        url_pattern=r"^https://news\.com/.*",
        field_selectors={"headline": "h1.old-class"},
    )
    ok = store.record_healed_selector("https://news.com/a1", "headline", "h1.old-class", "h1.new-class")
    assert ok is True
    pb = store.match_playbook("https://news.com/a1")
    assert pb is not None
    assert pb.field_selectors["headline"] == "h1.new-class"
    assert pb.healed_selectors["h1.old-class"] == "h1.new-class"


def test_gate_c_unmatched_url_returns_none(tmp_path: Path) -> None:
    store = SelectorPlaybookStore(db_path=tmp_path / "none.db")
    assert store.extract_zero_token("https://unknown.org/p/1", "<h1>Hello</h1>") is None
    assert store.record_healed_selector("https://unknown.org/p/1", "f", "#a", "#b") is False


def test_gate_d_extraction_latency_budget(tmp_path: Path) -> None:
    store = SelectorPlaybookStore(db_path=tmp_path / "lat.db")
    store.save_playbook("fast.com", r"^https://fast\.com/.*", {"title": "h1.t"})
    t0 = time.perf_counter()
    res = store.extract_zero_token("https://fast.com/1", "<h1 class='t'>Fast</h1>")
    assert res is not None and (time.perf_counter() - t0) * 1000.0 < 15.0


def test_gate_e_ast_audit() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

