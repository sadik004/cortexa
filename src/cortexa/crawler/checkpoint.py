"""Crash-Resilient SQLite WAL Crawl Checkpoint & Priority Frontier State Store."""
from __future__ import annotations

import contextlib
from pathlib import Path
import sqlite3
import time
from typing import Any, Dict, Iterator, List, Optional

from cortexa.crawler.dedup import canonicalize_url


class CrashResilientCheckpointStore:
    """Windows NTFS lock-free SQLite WAL store for crawl checkpoints and priority frontier resumption."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.db_path = str(db_path)
        self._is_memory = self.db_path == ":memory:" or self.db_path.startswith("file::memory:")
        self._mem_conn: Optional[sqlite3.Connection] = None
        if self._is_memory:
            self._mem_conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self._mem_conn.row_factory = sqlite3.Row
        self._init_schema()

    @contextlib.contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        if self._is_memory:
            if self._mem_conn is None:
                self._mem_conn = sqlite3.connect(self.db_path, check_same_thread=False)
                self._mem_conn.row_factory = sqlite3.Row
            yield self._mem_conn
            return
        conn = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._session() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS frontier_state (
                    crawl_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    depth INTEGER NOT NULL,
                    priority_score REAL NOT NULL,
                    status TEXT NOT NULL,
                    status_code INTEGER DEFAULT 0,
                    resolved_tier TEXT DEFAULT '',
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (crawl_id, url)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS crawl_checkpoints (
                    crawl_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    status_code INTEGER NOT NULL,
                    body TEXT NOT NULL,
                    resolved_tier TEXT NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (crawl_id, url)
                )
                """
            )

    def enqueue_if_new(self, crawl_id: str, url: str, depth: int, priority_score: float) -> bool:
        # [AI_SLOT_START: ENQUEUE_CRASH_RESUMABLE_FRONTIER_URL]
        canon = canonicalize_url(url)
        if not canon:
            return False
        with self._session() as conn:
            row = conn.execute(
                "SELECT status FROM frontier_state WHERE crawl_id = ? AND url = ?",
                (crawl_id, canon),
            ).fetchone()
            if row is not None and row["status"] == "COMPLETED":
                return False
            conn.execute(
                """
                INSERT OR REPLACE INTO frontier_state
                (crawl_id, url, depth, priority_score, status, updated_at)
                VALUES (?, ?, ?, ?, 'PENDING', ?)
                """,
                (crawl_id, canon, int(depth), float(priority_score), time.time()),
            )
        return True
        # [AI_SLOT_END: ENQUEUE_CRASH_RESUMABLE_FRONTIER_URL]

    def mark_completed(self, crawl_id: str, url: str, status_code: int = 200, resolved_tier: str = "TIER_1_HTTP") -> None:
        canon = canonicalize_url(url)
        with self._session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO frontier_state
                (crawl_id, url, depth, priority_score, status, status_code, resolved_tier, updated_at)
                VALUES (
                    ?, ?,
                    COALESCE((SELECT depth FROM frontier_state WHERE crawl_id = ? AND url = ?), 0),
                    COALESCE((SELECT priority_score FROM frontier_state WHERE crawl_id = ? AND url = ?), 1.0),
                    'COMPLETED', ?, ?, ?
                )
                """,
                (crawl_id, canon, crawl_id, canon, crawl_id, canon, int(status_code), resolved_tier, time.time()),
            )

    def save_page_checkpoint(
        self,
        crawl_id: str,
        url: str,
        status_code: int,
        body: str,
        resolved_tier: str = "TIER_1_HTTP",
    ) -> None:
        """Stores raw fetched response body and marks frontier state as COMPLETED atomically."""
        canon = canonicalize_url(url)
        now = time.time()
        with self._session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO crawl_checkpoints
                (crawl_id, url, status_code, body, resolved_tier, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (crawl_id, canon, int(status_code), body or "", resolved_tier, now),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO frontier_state
                (crawl_id, url, depth, priority_score, status, status_code, resolved_tier, updated_at)
                VALUES (
                    ?, ?,
                    COALESCE((SELECT depth FROM frontier_state WHERE crawl_id = ? AND url = ?), 0),
                    COALESCE((SELECT priority_score FROM frontier_state WHERE crawl_id = ? AND url = ?), 1.0),
                    'COMPLETED', ?, ?, ?
                )
                """,
                (crawl_id, canon, crawl_id, canon, crawl_id, canon, int(status_code), resolved_tier, now),
            )

    def get_page_checkpoint(self, crawl_id: str, url: str) -> Optional[Dict[str, Any]]:
        """Retrieves cached checkpoint response for crash recovery without re-fetching."""
        canon = canonicalize_url(url)
        with self._session() as conn:
            row = conn.execute(
                "SELECT status_code, body, resolved_tier, updated_at FROM crawl_checkpoints WHERE crawl_id = ? AND url = ?",
                (crawl_id, canon),
            ).fetchone()
            return dict(row) if row is not None else None

    def get_pending_frontier(self, crawl_id: str) -> List[Dict[str, Any]]:
        with self._session() as conn:
            rows = conn.execute(
                "SELECT url, depth, priority_score FROM frontier_state WHERE crawl_id = ? AND status = 'PENDING' ORDER BY priority_score DESC",
                (crawl_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_completed_urls(self, crawl_id: str) -> List[str]:
        with self._session() as conn:
            rows = conn.execute(
                "SELECT url FROM frontier_state WHERE crawl_id = ? AND status = 'COMPLETED'",
                (crawl_id,),
            ).fetchall()
            return [r["url"] for r in rows]

    def close(self) -> None:
        if self._mem_conn is not None:
            self._mem_conn.close()
            self._mem_conn = None

