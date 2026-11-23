# File: E:\Cortexa\src\cortexa\knowledge\clearance_vault.py
from __future__ import annotations

import contextlib
import json
from pathlib import Path
import sqlite3
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Optional, Union
from urllib.parse import urlparse

from cortexa.contracts.clearance import ClearanceLease
from cortexa.contracts.config import default_data_dir


class ClearanceLeaseVault:
    """SQLite WAL-backed vault storing anti-bot clearance cookies bound to User-Agent & Proxy."""

    def __init__(self, db_path: Optional[Union[str, Path]] = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else (default_data_dir() / "cortexa_kb.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @staticmethod
    def normalize_domain(url_or_domain: str) -> str:
        raw = str(url_or_domain or "").strip().lower()
        if "://" in raw:
            return (urlparse(raw).hostname or raw).lower()
        return raw.split("/")[0].split(":")[0]

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kb_clearance_leases (
                    domain TEXT NOT NULL,
                    proxy_url TEXT NOT NULL,
                    cookies_json TEXT NOT NULL,
                    user_agent TEXT NOT NULL,
                    ja4_profile TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    ttl_seconds REAL NOT NULL,
                    PRIMARY KEY (domain, proxy_url)
                );
                """
            )

    def commit_lease(
        self,
        url_or_domain: str,
        cookies: Dict[str, str],
        user_agent: str,
        proxy_url: str = "direct",
        ja4_profile: str = "chrome131",
        ttl_seconds: float = 1800.0,
    ) -> ClearanceLease:
        domain = self.normalize_domain(url_or_domain)
        proxy = proxy_url or "direct"
        lease = ClearanceLease(
            domain=domain,
            cookies=dict(cookies),
            user_agent=user_agent,
            proxy_url=proxy,
            ja4_profile=ja4_profile,
            created_at=time.time(),
            ttl_seconds=ttl_seconds,
        )
        cookies_json = json.dumps(lease.cookies)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO kb_clearance_leases (
                    domain, proxy_url, cookies_json, user_agent, ja4_profile, created_at, ttl_seconds
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(domain, proxy_url) DO UPDATE SET
                    cookies_json = excluded.cookies_json,
                    user_agent = excluded.user_agent,
                    ja4_profile = excluded.ja4_profile,
                    created_at = excluded.created_at,
                    ttl_seconds = excluded.ttl_seconds;
                """,
                (
                    lease.domain,
                    lease.proxy_url,
                    cookies_json,
                    lease.user_agent,
                    lease.ja4_profile,
                    lease.created_at,
                    lease.ttl_seconds,
                ),
            )
        return lease

    def get_valid_lease(self, url_or_domain: str, proxy_url: str = "direct") -> Optional[ClearanceLease]:
        domain = self.normalize_domain(url_or_domain)
        proxy = proxy_url or "direct"
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                """
                SELECT cookies_json, user_agent, ja4_profile, created_at, ttl_seconds
                FROM kb_clearance_leases
                WHERE domain = ? AND proxy_url = ?;
                """,
                (domain, proxy),
            )
            row = cur.fetchone()
        if not row:
            return None

        cookies = json.loads(row[0])
        lease = ClearanceLease(
            domain=domain,
            cookies=cookies,
            user_agent=row[1],
            proxy_url=proxy,
            ja4_profile=row[2],
            created_at=row[3],
            ttl_seconds=row[4],
        )
        if lease.is_valid(proxy_url=proxy):
            return lease

        self.invalidate_lease(domain, proxy_url=proxy)
        return None

    def invalidate_lease(self, url_or_domain: str, proxy_url: str = "direct") -> bool:
        domain = self.normalize_domain(url_or_domain)
        proxy = proxy_url or "direct"
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "DELETE FROM kb_clearance_leases WHERE domain = ? AND proxy_url = ?;",
                (domain, proxy),
            )
            return cur.rowcount > 0

