# File: E:\Cortexa\src\cortexa\knowledge\selector_playbook.py
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
from pathlib import Path

_logger = logging.getLogger(__name__)
import re
import sqlite3
import time
from typing import Any, Dict, Optional, Union
from urllib.parse import urlparse

from cortexa.contracts.models import SitePlaybookDTO


class SelectorPlaybookStore:
    """SQLite WAL-backed Zero-Token Playbook Store for CSS selectors, healed selectors & hydration paths."""

    def __init__(self, db_path: Union[str, Path] = "E:/Cortexa/data/cortexa_kb.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @staticmethod
    def _extract_domain(url_or_domain: str) -> str:
        raw = str(url_or_domain or "").strip().lower()
        if "://" in raw:
            return (urlparse(raw).hostname or raw).lower()
        return raw.split("/")[0].split(":")[0]

    def _init_db(self) -> None:
        with contextlib.closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS kb_site_playbooks (
                        playbook_id TEXT PRIMARY KEY,
                        domain TEXT NOT NULL,
                        url_pattern TEXT NOT NULL,
                        field_selectors_json TEXT NOT NULL,
                        healed_selectors_json TEXT NOT NULL,
                        hydration_paths_json TEXT NOT NULL,
                        pagination_rule_json TEXT NOT NULL,
                        confidence_score REAL NOT NULL,
                        tokens_saved_total INTEGER NOT NULL,
                        updated_at REAL NOT NULL
                    );
                    """
                )

    def save_playbook(
        self,
        domain: str,
        url_pattern: str,
        field_selectors: Optional[Dict[str, str]] = None,
        hydration_paths: Optional[Dict[str, str]] = None,
        pagination_rule: Optional[Dict[str, Any]] = None,
    ) -> SitePlaybookDTO:
        norm_dom = self._extract_domain(domain)
        pid = hashlib.sha256(f"{norm_dom}:{url_pattern}".encode()).hexdigest()[:24]
        now = time.time()
        f_sel = field_selectors or {}
        h_paths = hydration_paths or {}
        p_rule = pagination_rule or {}

        with contextlib.closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                cur = conn.execute(
                    "SELECT healed_selectors_json, tokens_saved_total FROM kb_site_playbooks WHERE playbook_id = ?;",
                    (pid,),
                )
                row = cur.fetchone()
                if row:
                    healed_selectors = json.loads(row[0])
                    tokens_saved = int(row[1])
                else:
                    healed_selectors = {}
                    tokens_saved = 0

                conn.execute(
                    """
                    INSERT INTO kb_site_playbooks (
                        playbook_id, domain, url_pattern, field_selectors_json,
                        healed_selectors_json, hydration_paths_json, pagination_rule_json,
                        confidence_score, tokens_saved_total, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(playbook_id) DO UPDATE SET
                        domain = excluded.domain,
                        url_pattern = excluded.url_pattern,
                        field_selectors_json = excluded.field_selectors_json,
                        hydration_paths_json = excluded.hydration_paths_json,
                        pagination_rule_json = excluded.pagination_rule_json,
                        updated_at = excluded.updated_at;
                    """,
                    (
                        pid,
                        norm_dom,
                        url_pattern,
                        json.dumps(f_sel),
                        json.dumps(healed_selectors),
                        json.dumps(h_paths),
                        json.dumps(p_rule),
                        1.0,
                        tokens_saved,
                        now,
                    ),
                )

        return SitePlaybookDTO(
            playbook_id=pid,
            domain=norm_dom,
            url_pattern=url_pattern,
            field_selectors=dict(f_sel),
            healed_selectors=healed_selectors,
            hydration_paths=dict(h_paths),
            pagination_rule=dict(p_rule),
            confidence_score=1.0,
            tokens_saved_total=tokens_saved,
            updated_at=now,
        )

    def match_playbook(self, url: str) -> Optional[SitePlaybookDTO]:
        domain = self._extract_domain(url)
        with contextlib.closing(sqlite3.connect(self.db_path)) as conn:
            cur = conn.execute(
                """
                SELECT playbook_id, domain, url_pattern, field_selectors_json,
                       healed_selectors_json, hydration_paths_json, pagination_rule_json,
                       confidence_score, tokens_saved_total, updated_at
                FROM kb_site_playbooks
                WHERE domain = ?;
                """,
                (domain,),
            )
            rows = cur.fetchall()

        for row in rows:
            pat = row[2]
            try:
                if re.search(pat, url):
                    return SitePlaybookDTO(
                        playbook_id=row[0],
                        domain=row[1],
                        url_pattern=row[2],
                        field_selectors=json.loads(row[3]),
                        healed_selectors=json.loads(row[4]),
                        hydration_paths=json.loads(row[5]),
                        pagination_rule=json.loads(row[6]),
                        confidence_score=float(row[7]),
                        tokens_saved_total=int(row[8]),
                        updated_at=float(row[9]),
                    )
            except re.error as exc:
                _logger.warning("Skipping invalid playbook url regex: %s", exc)
                continue
        return None

    def record_healed_selector(self, url: str, field_name: str, broken_selector: str, healed_selector: str) -> bool:
        pb = self.match_playbook(url)
        if pb is None:
            return False

        pb.field_selectors[field_name] = healed_selector
        pb.healed_selectors[broken_selector] = healed_selector
        now = time.time()

        with contextlib.closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                cur = conn.execute(
                    """
                    UPDATE kb_site_playbooks
                    SET field_selectors_json = ?,
                        healed_selectors_json = ?,
                        updated_at = ?
                    WHERE playbook_id = ?;
                    """,
                    (
                        json.dumps(pb.field_selectors),
                        json.dumps(pb.healed_selectors),
                        now,
                        pb.playbook_id,
                    ),
                )
                return cur.rowcount > 0

    @staticmethod
    def _extract_balanced_inner_html(tag: str, attr_pattern: str, html: str) -> Optional[str]:
        open_re = re.compile(rf"<({tag})\b[^>]*{attr_pattern}[^>]*>", re.IGNORECASE)
        m_open = open_re.search(html or "")
        if not m_open:
            return None
        matched_tag = re.escape(m_open.group(1))
        start_idx = m_open.end()
        token_re = re.compile(rf"<(/?)({matched_tag})\b([^>]*)>", re.IGNORECASE)
        depth = 1
        for m in token_re.finditer(html, start_idx):
            is_close = bool(m.group(1))
            is_self_close = m.group(3).rstrip().endswith("/")
            if is_close:
                depth -= 1
                if depth == 0:
                    return html[start_idx : m.start()]
            elif not is_self_close:
                depth += 1
        return html[start_idx:]

    @classmethod
    def _extract_by_selector(cls, sel: str, html: str) -> Optional[str]:
        val: Optional[str] = None
        if "." in sel and "#" not in sel:
            parts = sel.split(".", 1)
            tag = parts[0].strip() or "[a-zA-Z0-9_-]+"
            cls_name = re.escape(parts[1].strip())
            attr_pat = rf"class=['\"][^'\"]*?\b{cls_name}\b[^'\"]*?['\"]"
            val = cls._extract_balanced_inner_html(tag, attr_pat, html)
        elif "#" in sel:
            parts = sel.split("#", 1)
            tag = parts[0].strip() or "[a-zA-Z0-9_-]+"
            id_name = re.escape(parts[1].strip())
            attr_pat = rf"id=['\"][^'\"]*?\b{id_name}\b[^'\"]*?['\"]"
            val = cls._extract_balanced_inner_html(tag, attr_pat, html)
        if val is not None:
            return " ".join(re.sub(r"<[^>]+>", " ", val).split()).strip()
        return None

    def extract_zero_token(self, url: str, html: str) -> Optional[Dict[str, Any]]:
        pb = self.match_playbook(url)
        if pb is None:
            return None

        out: Dict[str, Any] = {}
        for field_name, sel in pb.field_selectors.items():
            val = self._extract_by_selector(sel, html)
            if val is not None:
                out[field_name] = val

        if not out:
            return None

        out["_zero_token_replay"] = True
        extracted_chars = sum(len(str(v)) for k, v in out.items() if not k.startswith("_"))
        token_delta = max(1, (len(html or "") - extracted_chars) // 4)
        with contextlib.closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE kb_site_playbooks
                    SET tokens_saved_total = tokens_saved_total + ?,
                        updated_at = ?
                    WHERE playbook_id = ?;
                    """,
                    (token_delta, time.time(), pb.playbook_id),
                )
        return out

