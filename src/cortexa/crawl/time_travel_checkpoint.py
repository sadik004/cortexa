"""SQLite WAL Crash-Resilient Crawl Checkpointer & Wayback CDX Archive Fallback Engine (TAB 107)."""
from __future__ import annotations

import contextlib
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
from typing import Iterator, List, Optional, Sequence
from urllib.parse import quote


_CDX_TS_RE = re.compile(r"^\d{14}$")


@dataclass(frozen=True)
class CheckpointRecord:
    crawl_id: str
    url: str
    status_code: int
    is_success: bool
    content_hash: str


class TimeTravelCheckpointEngine:
    """SQLite WAL crash-resilient crawl checkpointer with Wayback Machine CDX id_ raw snapshot fallback."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS crawl_checkpoints (
                    crawl_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    status_code INTEGER NOT NULL,
                    is_success INTEGER NOT NULL,
                    content_hash TEXT NOT NULL,
                    PRIMARY KEY (crawl_id, url)
                )
                """
            )

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def save_checkpoint(self, rec: CheckpointRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO crawl_checkpoints
                (crawl_id, url, status_code, is_success, content_hash)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    rec.crawl_id,
                    rec.url,
                    int(rec.status_code),
                    1 if rec.is_success else 0,
                    rec.content_hash,
                ),
            )

    def filter_remaining_urls(
        self, crawl_id: str, candidate_urls: Sequence[str]
    ) -> List[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT url FROM crawl_checkpoints WHERE crawl_id = ? AND is_success = 1",
                (crawl_id,),
            ).fetchall()
        done = {r[0] for r in rows}
        return [u for u in candidate_urls if u not in done]

    @staticmethod
    def build_wayback_cdx_query_url(
        target_url: str, limit: int = 1, latest: bool = True
    ) -> str:
        encoded = quote(target_url, safe="")
        sort_suffix = "&sort=reverse" if latest else ""
        return (
            f"https://web.archive.org/cdx/search/cdx?url={encoded}"
            f"&output=json&fl=timestamp,original&filter=statuscode:200&collapse=digest&limit={int(limit)}{sort_suffix}"
        )

    @staticmethod
    def parse_cdx_and_build_raw_replay_url(
        cdx_json_rows: Sequence[Sequence[str]],
    ) -> Optional[str]:
        if not cdx_json_rows or len(cdx_json_rows) < 2:
            return None

        header = [str(c).strip().lower() for c in cdx_json_rows[0]]
        has_header = "timestamp" in header or "original" in header
        ts_idx = header.index("timestamp") if "timestamp" in header else 0
        orig_idx = header.index("original") if "original" in header else 1
        status_idx: Optional[int] = None
        if "statuscode" in header:
            status_idx = header.index("statuscode")
        elif "status" in header:
            status_idx = header.index("status")

        data_rows = cdx_json_rows[1:] if has_header else cdx_json_rows
        for row in reversed(data_rows):
            if len(row) <= max(ts_idx, orig_idx):
                continue
            ts = str(row[ts_idx]).strip()
            orig = str(row[orig_idx]).strip()
            if not _CDX_TS_RE.fullmatch(ts):
                continue
            if not orig.startswith(("http://", "https://")):
                continue
            eff_status_idx = status_idx
            if eff_status_idx is None and len(row) >= 3 and str(row[2]).strip().isdigit():
                eff_status_idx = 2
            if eff_status_idx is not None and len(row) > eff_status_idx:
                if str(row[eff_status_idx]).strip() != "200":
                    continue
            return f"https://web.archive.org/web/{ts}id_/{orig}"
        return None
