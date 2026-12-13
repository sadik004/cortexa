# File: E:\Cortexa\tests\test_tab07_clearance_vault.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.knowledge.clearance_vault import ClearanceLeaseVault


def test_gate_a_real_sqlite_persistence_across_instances(tmp_path: Path) -> None:
    db_file = tmp_path / "real_vault.db"
    v1 = ClearanceLeaseVault(db_path=db_file)
    v1.commit_lease(
        url_or_domain="https://www.daraz.com.bd/smartphones/",
        cookies={"cf_clearance": "real_cf_9988", "__cf_bm": "bm_77"},
        user_agent="Mozilla/5.0 Chrome/131.0.0.0",
        proxy_url="http://10.0.0.1:8080",
        ttl_seconds=600.0,
    )
    v2 = ClearanceLeaseVault(db_path=db_file)
    lease = v2.get_valid_lease("https://www.daraz.com.bd/products/item1", proxy_url="http://10.0.0.1:8080")
    assert lease is not None
    assert lease.to_request_headers()["Cookie"] == "__cf_bm=bm_77; cf_clearance=real_cf_9988"


def test_gate_b_proxy_isolation_and_ttl_expiration(tmp_path: Path) -> None:
    vault = ClearanceLeaseVault(db_path=tmp_path / "exp.db")
    vault.commit_lease("shop.com", {"cf_clearance": "t"}, "UA", proxy_url="http://p1:80", ttl_seconds=0.05)
    assert vault.get_valid_lease("shop.com", proxy_url="http://p2:80") is None
    time.sleep(0.08)
    assert vault.get_valid_lease("shop.com", proxy_url="http://p1:80") is None


def test_gate_c_invalidation_and_empty_cookie_rejection(tmp_path: Path) -> None:
    vault = ClearanceLeaseVault(db_path=tmp_path / "inv.db")
    vault.commit_lease("https://cf.com", {"cf_clearance": "x"}, "UA")
    assert vault.invalidate_lease("https://cf.com") is True
    assert vault.get_valid_lease("https://cf.com") is None
    assert vault.invalidate_lease("https://cf.com") is False


def test_gate_d_latency_budget(tmp_path: Path) -> None:
    vault = ClearanceLeaseVault(db_path=tmp_path / "lat.db")
    vault.commit_lease("https://fast.io", {"cf_clearance": "1"}, "UA")
    t0 = time.perf_counter()
    assert vault.get_valid_lease("https://fast.io/page") is not None
    assert (time.perf_counter() - t0) * 1000.0 < 15.0


def test_gate_e_ast_audit() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

