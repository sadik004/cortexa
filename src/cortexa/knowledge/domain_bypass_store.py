# File: E:\Cortexa\src\cortexa\knowledge\domain_bypass_store.py
from __future__ import annotations

import contextlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Dict, Optional, Union
from urllib.parse import urlparse

from cortexa.contracts.models import DomainBypassRecipeDTO, TransportTier


class DomainBypassStore:
    """SQLite WAL persistent store for per-domain winning transport tiers, WAF types, and EWMA latency."""

    TIER_ESCALATION_MAP = {
        TransportTier.T0_CACHE: TransportTier.T1_HTTP,
        TransportTier.T1_HTTP: TransportTier.T2_JA4_TLS,
        TransportTier.T2_JA4_TLS: TransportTier.T3_STEALTH_BROWSER,
        TransportTier.T3_STEALTH_BROWSER: TransportTier.T3_STEALTH_BROWSER,
    }

    def __init__(self, db_path: Union[str, Path] = "E:/Cortexa/data/cortexa_kb.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @staticmethod
    def extract_domain(url_or_domain: str) -> str:
        raw = str(url_or_domain or "").strip().lower()
        if not raw:
            return ""
        if "://" in raw:
            parsed = urlparse(raw)
            return (parsed.hostname or raw).lower()
        return raw.split("/")[0].split(":")[0].lower()

    def _init_db(self) -> None:
        with contextlib.closing(sqlite3.connect(self.db_path, timeout=10.0)) as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS kb_domain_bypass (
                        domain TEXT PRIMARY KEY,
                        waf_vendor TEXT,
                        winning_tier TEXT,
                        stealth_profile_id TEXT,
                        clearance_cookies_json TEXT,
                        custom_headers_json TEXT,
                        safe_rate_limit_rpm INTEGER,
                        ewma_rtt_ms REAL,
                        success_count INTEGER,
                        fail_count INTEGER,
                        lease_expires_at REAL,
                        updated_at REAL
                    )
                    """
                )

    def get_recipe(self, url_or_domain: str) -> Optional[DomainBypassRecipeDTO]:
        domain = self.extract_domain(url_or_domain)
        if not domain:
            return None
        with contextlib.closing(sqlite3.connect(self.db_path, timeout=10.0)) as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT domain, waf_vendor, winning_tier, stealth_profile_id,
                       clearance_cookies_json, custom_headers_json, safe_rate_limit_rpm,
                       ewma_rtt_ms, success_count, fail_count, lease_expires_at, updated_at
                FROM kb_domain_bypass
                WHERE domain = ?
                """,
                (domain,),
            )
            row = cur.fetchone()
            if not row:
                return None
            return DomainBypassRecipeDTO(
                domain=row[0],
                waf_vendor=row[1],
                winning_tier=TransportTier(row[2]),
                stealth_profile_id=row[3],
                clearance_cookies=json.loads(row[4] or "{}"),
                custom_headers=json.loads(row[5] or "{}"),
                safe_rate_limit_rpm=int(row[6]),
                ewma_rtt_ms=float(row[7]),
                success_count=int(row[8]),
                fail_count=int(row[9]),
                lease_expires_at=float(row[10]),
                updated_at=float(row[11]),
            )

    def record_outcome(
        self,
        url_or_domain: str,
        tier: TransportTier,
        success: bool = True,
        waf_vendor: str = "none",
        stealth_profile_id: str = "win11_nvidia_rtx4070",
        rtt_ms: float = 80.0,
        clearance_cookies: Optional[Dict[str, str]] = None,
        custom_headers: Optional[Dict[str, str]] = None,
        safe_rate_limit_rpm: int = 60,
    ) -> DomainBypassRecipeDTO:
        domain = self.extract_domain(url_or_domain)
        if not domain:
            raise ValueError("Domain cannot be empty")
        existing = self.get_recipe(domain)
        now = time.time()
        cookies = clearance_cookies if clearance_cookies is not None else (existing.clearance_cookies if existing else {})
        headers = custom_headers if custom_headers is not None else (existing.custom_headers if existing else {})

        if existing is None:
            ewma = float(rtt_ms)
            s_cnt = 1 if success else 0
            f_cnt = 0 if success else 1
            win_tier = tier if success else self.TIER_ESCALATION_MAP.get(tier, TransportTier.T3_STEALTH_BROWSER)
            recipe = DomainBypassRecipeDTO(
                domain=domain,
                waf_vendor=waf_vendor,
                winning_tier=win_tier,
                stealth_profile_id=stealth_profile_id,
                clearance_cookies=cookies,
                custom_headers=headers,
                safe_rate_limit_rpm=safe_rate_limit_rpm,
                ewma_rtt_ms=round(ewma, 3),
                success_count=s_cnt,
                fail_count=f_cnt,
                lease_expires_at=0.0,
                updated_at=now,
            )
        else:
            ewma = round(0.8 * existing.ewma_rtt_ms + 0.2 * float(rtt_ms), 3)
            s_cnt = existing.success_count + (1 if success else 0)
            f_cnt = existing.fail_count + (0 if success else 1)
            win_tier = tier if success else self.TIER_ESCALATION_MAP.get(tier, TransportTier.T3_STEALTH_BROWSER)
            vendor = waf_vendor if waf_vendor != "none" else existing.waf_vendor
            profile = stealth_profile_id if stealth_profile_id != "win11_nvidia_rtx4070" else existing.stealth_profile_id
            rpm = safe_rate_limit_rpm if safe_rate_limit_rpm != 60 else existing.safe_rate_limit_rpm
            recipe = DomainBypassRecipeDTO(
                domain=domain,
                waf_vendor=vendor,
                winning_tier=win_tier,
                stealth_profile_id=profile,
                clearance_cookies=cookies,
                custom_headers=headers,
                safe_rate_limit_rpm=rpm,
                ewma_rtt_ms=ewma,
                success_count=s_cnt,
                fail_count=f_cnt,
                lease_expires_at=existing.lease_expires_at,
                updated_at=now,
            )

        with contextlib.closing(sqlite3.connect(self.db_path, timeout=10.0)) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO kb_domain_bypass (
                        domain, waf_vendor, winning_tier, stealth_profile_id,
                        clearance_cookies_json, custom_headers_json, safe_rate_limit_rpm,
                        ewma_rtt_ms, success_count, fail_count, lease_expires_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(domain) DO UPDATE SET
                        waf_vendor=excluded.waf_vendor,
                        winning_tier=excluded.winning_tier,
                        stealth_profile_id=excluded.stealth_profile_id,
                        clearance_cookies_json=excluded.clearance_cookies_json,
                        custom_headers_json=excluded.custom_headers_json,
                        safe_rate_limit_rpm=excluded.safe_rate_limit_rpm,
                        ewma_rtt_ms=excluded.ewma_rtt_ms,
                        success_count=excluded.success_count,
                        fail_count=excluded.fail_count,
                        lease_expires_at=excluded.lease_expires_at,
                        updated_at=excluded.updated_at
                    """,
                    (
                        recipe.domain,
                        recipe.waf_vendor,
                        recipe.winning_tier.value,
                        recipe.stealth_profile_id,
                        json.dumps(recipe.clearance_cookies),
                        json.dumps(recipe.custom_headers),
                        recipe.safe_rate_limit_rpm,
                        recipe.ewma_rtt_ms,
                        recipe.success_count,
                        recipe.fail_count,
                        recipe.lease_expires_at,
                        recipe.updated_at,
                    ),
                )
        return recipe

