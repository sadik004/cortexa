"""PostgreSQL 18 JSONB Exporter with GIN Indexing, Idempotent Upsert & Containment Queries."""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Mapping, Optional, Sequence

_logger = logging.getLogger(__name__)


class PostgresJSONBExporter:
    """PostgreSQL JSONB storage adapter with GIN index DDL, idempotent UPSERT, and SQLite-compatible fallback."""

    def __init__(
        self,
        dsn: str = "postgresql://localhost/cortexa",
        table_name: str = "cortexa_records",
        fallback_sqlite_path: Optional[str] = None,
    ) -> None:
        self.dsn = str(dsn or "postgresql://localhost/cortexa")
        self.table_name = "".join(ch for ch in table_name if ch.isalnum() or ch == "_") or "cortexa_records"
        if self.dsn.startswith("sqlite:///"):
            self.fallback_sqlite_path = self.dsn[len("sqlite:///") :] or ":memory:"
        else:
            self.fallback_sqlite_path = fallback_sqlite_path or ":memory:"

        self._driver = "sqlite_compat"
        self._conn: Any = None
        self.warnings: List[str] = []
        driver_errors: List[str] = []
        if self.dsn.startswith(("postgres://", "postgresql://")) and fallback_sqlite_path is None:
            for mod_name in ("psycopg", "psycopg2"):
                try:
                    mod = __import__(mod_name)
                    self._conn = mod.connect(self.dsn)
                    self._driver = mod_name
                    break
                except Exception as exc:
                    driver_errors.append(f"{mod_name}: {exc}")
                    _logger.warning("Postgres driver %s connection attempt failed: %s", mod_name, exc)
                    continue
        if self._conn is None:
            if self.dsn.startswith(("postgres://", "postgresql://")):
                msg = (
                    "FALLBACK_SQLITE_COMPAT: PostgreSQL driver/connection unavailable "
                    f"({'; '.join(driver_errors) or 'fallback path configured'}); "
                    f"using SQLite compatibility backend ({self.fallback_sqlite_path})"
                )
                self.warnings.append(msg)
                _logger.warning(msg)
            if self.fallback_sqlite_path != ":memory:":
                Path(self.fallback_sqlite_path).parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(self.fallback_sqlite_path, check_same_thread=False)
            self._driver = "sqlite_compat"
        self.ensure_table()

    @property
    def driver(self) -> str:
        return self._driver

    def get_postgres_ddl(self) -> str:
        return (
            f"CREATE TABLE IF NOT EXISTS {self.table_name} ("
            "record_key TEXT PRIMARY KEY, "
            "url TEXT, "
            "payload JSONB NOT NULL, "
            "created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP);\n"
            f"CREATE INDEX IF NOT EXISTS idx_{self.table_name}_payload_gin "
            f"ON {self.table_name} USING GIN (payload jsonb_path_ops);"
        )

    def ensure_table(self) -> None:
        if self._driver in ("psycopg", "psycopg2"):
            with self._conn.cursor() as cur:
                cur.execute(self.get_postgres_ddl())
            self._conn.commit()
        else:
            with self._conn:
                self._conn.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS {self.table_name} (
                        record_key TEXT PRIMARY KEY,
                        url TEXT,
                        payload TEXT NOT NULL,
                        created_at REAL DEFAULT (strftime('%s', 'now'))
                    );
                    """
                )

    def upsert_records(self, records: Sequence[Mapping[str, Any]]) -> int:
        count = 0
        if self._driver in ("psycopg", "psycopg2"):
            sql = (
                f"INSERT INTO {self.table_name} (record_key, url, payload) "
                "VALUES (%s, %s, %s::jsonb) "
                "ON CONFLICT (record_key) DO UPDATE SET url = EXCLUDED.url, payload = EXCLUDED.payload;"
            )
            with self._conn.cursor() as cur:
                for rec in records:
                    p_str = json.dumps(dict(rec), ensure_ascii=False, sort_keys=True, default=str)
                    rkey = str(
                        rec.get("id")
                        or rec.get("record_key")
                        or rec.get("url")
                        or hashlib.sha256(p_str.encode("utf-8")).hexdigest()[:32]
                    )
                    cur.execute(sql, (rkey, str(rec.get("url", "")), p_str))
                    count += 1
            self._conn.commit()
        else:
            sql = (
                f"INSERT INTO {self.table_name} (record_key, url, payload) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT(record_key) DO UPDATE SET url = excluded.url, payload = excluded.payload;"
            )
            with self._conn:
                for rec in records:
                    p_str = json.dumps(dict(rec), ensure_ascii=False, sort_keys=True, default=str)
                    rkey = str(
                        rec.get("id")
                        or rec.get("record_key")
                        or rec.get("url")
                        or hashlib.sha256(p_str.encode("utf-8")).hexdigest()[:32]
                    )
                    self._conn.execute(sql, (rkey, str(rec.get("url", "")), p_str))
                    count += 1
        return count

    def query_containment(
        self, contains_filter: Optional[Mapping[str, Any]] = None, limit: int = 100
    ) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        if self._driver in ("psycopg", "psycopg2"):
            with self._conn.cursor() as cur:
                if contains_filter:
                    f_json = json.dumps(dict(contains_filter), ensure_ascii=False)
                    cur.execute(
                        f"SELECT record_key, url, payload FROM {self.table_name} WHERE payload @> %s::jsonb LIMIT %s",
                        (f_json, int(limit)),
                    )
                else:
                    cur.execute(
                        f"SELECT record_key, url, payload FROM {self.table_name} LIMIT %s",
                        (int(limit),),
                    )
                for rkey, url, payload in cur.fetchall():
                    doc = payload if isinstance(payload, dict) else json.loads(str(payload))
                    doc.setdefault("record_key", rkey)
                    doc.setdefault("url", url)
                    out.append(doc)
        else:
            cur = self._conn.execute(f"SELECT record_key, url, payload FROM {self.table_name}")
            for rkey, url, payload in cur.fetchall():
                doc = json.loads(str(payload)) if isinstance(payload, str) else dict(payload)
                if contains_filter and not all(doc.get(k) == v for k, v in contains_filter.items()):
                    continue
                doc.setdefault("record_key", rkey)
                doc.setdefault("url", url)
                out.append(doc)
                if len(out) >= int(limit):
                    break
        return out

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception as exc:
                self.warnings.append(f"CLOSE_WARNING: {exc}")
                _logger.warning("PostgresJSONBExporter close error: %s", exc)
            self._conn = None

