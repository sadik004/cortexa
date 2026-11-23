"""RFC 9110 Conditional ETag / 304 Not Modified Cache & SQLite WAL Delta Store."""
from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
import difflib
import hashlib
import json
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Dict, Iterator, List, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


@dataclass
class ConditionalCacheResult:
    url: str
    status: str  # "ADDED" | "UNCHANGED" | "MODIFIED"
    body: str = ""
    structured_data: Dict[str, Any] = field(default_factory=dict)
    changed_fields: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    line_diff: List[str] = field(default_factory=list)
    from_304_cache: bool = False


class ETagConditionalCache:
    """Windows-safe SQLite WAL conditional ETag/Last-Modified cache and diff engine."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._is_memory = self.db_path == ":memory:" or self.db_path.startswith("file::memory:")
        self._mem_conn: Optional[sqlite3.Connection] = None
        if self._is_memory:
            self._mem_conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self._mem_conn.row_factory = sqlite3.Row
        self._init_schema()

    @staticmethod
    def canonicalize_url(url: str) -> str:
        p = urlparse(url.strip())
        scheme = (p.scheme or "https").lower()
        netloc = (p.netloc or "").lower()
        path = p.path or "/"
        if path != "/" and path.endswith("/"):
            path = path.rstrip("/")
        sorted_q = urlencode(sorted(parse_qsl(p.query, keep_blank_values=True)))
        return urlunparse((scheme, netloc, path, "", sorted_q, ""))

    @contextlib.contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        if self._is_memory:
            with self._lock:
                if self._mem_conn is None:
                    self._mem_conn = sqlite3.connect(self.db_path, check_same_thread=False)
                    self._mem_conn.row_factory = sqlite3.Row
                with self._mem_conn:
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
                CREATE TABLE IF NOT EXISTS http_etag_cache (
                    url TEXT PRIMARY KEY,
                    etag TEXT,
                    last_modified TEXT,
                    sha256_hex TEXT NOT NULL,
                    body TEXT NOT NULL,
                    structured_json TEXT NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )

    def get_conditional_headers(self, url: str) -> Dict[str, str]:
        canon = self.canonicalize_url(url)
        with self._session() as conn:
            row = conn.execute(
                "SELECT etag, last_modified FROM http_etag_cache WHERE url = ?",
                (canon,),
            ).fetchone()
        headers: Dict[str, str] = {}
        if row is not None:
            if row["etag"]:
                headers["If-None-Match"] = str(row["etag"])
            if row["last_modified"]:
                headers["If-Modified-Since"] = str(row["last_modified"])
        return headers

    def process_response(
        self,
        url: str,
        http_status: int,
        body: str = "",
        structured_data: Optional[Dict[str, Any]] = None,
        etag: Optional[str] = None,
        last_modified: Optional[str] = None,
    ) -> ConditionalCacheResult:
        canon = self.canonicalize_url(url)
        with self._session() as conn:
            row = conn.execute(
                "SELECT etag, last_modified, sha256_hex, body, structured_json FROM http_etag_cache WHERE url = ?",
                (canon,),
            ).fetchone()

            if int(http_status) == 304:
                if row is not None:
                    cached_struct = json.loads(row["structured_json"] or "{}")
                    return ConditionalCacheResult(
                        url=canon,
                        status="UNCHANGED",
                        body=str(row["body"]),
                        structured_data=cached_struct,
                        from_304_cache=True,
                    )
                return ConditionalCacheResult(
                    url=canon,
                    status="MISS_304",
                    body="",
                    structured_data={},
                    from_304_cache=False,
                )

            if not (200 <= int(http_status) < 300):
                return ConditionalCacheResult(
                    url=canon,
                    status=f"SKIPPED_HTTP_{int(http_status)}",
                    body=body,
                    structured_data=dict(structured_data or {}),
                    from_304_cache=False,
                )

            new_sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
            new_struct = dict(structured_data or {})
            new_json_str = json.dumps(new_struct, sort_keys=True, ensure_ascii=False)
            now = time.time()

            if row is None:
                conn.execute(
                    """
                    INSERT INTO http_etag_cache (url, etag, last_modified, sha256_hex, body, structured_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (canon, etag, last_modified, new_sha, body, new_json_str, now),
                )
                return ConditionalCacheResult(url=canon, status="ADDED", body=body, structured_data=new_struct)

            old_struct = json.loads(row["structured_json"] or "{}")
            changed_fields: Dict[str, Dict[str, Any]] = {}
            for k in set(old_struct.keys()) | set(new_struct.keys()):
                if old_struct.get(k) != new_struct.get(k):
                    changed_fields[k] = {"old": old_struct.get(k), "new": new_struct.get(k)}

            if row["sha256_hex"] == new_sha and not changed_fields:
                if row["etag"] != etag or row["last_modified"] != last_modified:
                    conn.execute(
                        "UPDATE http_etag_cache SET etag = ?, last_modified = ?, updated_at = ? WHERE url = ?",
                        (etag, last_modified, now, canon),
                    )
                return ConditionalCacheResult(url=canon, status="UNCHANGED", body=body, structured_data=new_struct)

            old_body = str(row["body"] or "")
            diff_lines = [
                line
                for line in difflib.unified_diff(old_body.splitlines(), body.splitlines(), lineterm="", n=0)
                if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
            ]
            conn.execute(
                """
                UPDATE http_etag_cache
                SET etag = ?, last_modified = ?, sha256_hex = ?, body = ?, structured_json = ?, updated_at = ?
                WHERE url = ?
                """,
                (etag, last_modified, new_sha, body, new_json_str, now, canon),
            )
            return ConditionalCacheResult(
                url=canon,
                status="MODIFIED",
                body=body,
                structured_data=new_struct,
                changed_fields=changed_fields,
                line_diff=diff_lines[:50],
            )

    def close(self) -> None:
        if self._mem_conn is not None:
            self._mem_conn.close()
            self._mem_conn = None

