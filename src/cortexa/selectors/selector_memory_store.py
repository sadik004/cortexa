from __future__ import annotations





import sqlite3

import time

from typing import Optional

from pydantic import BaseModel





class PlaybookEntry(BaseModel):

    domain: str

    action_key: str

    selector: str

    hit_count: int

    fail_count: int

    score: float





class SQLiteSelectorMemoryStore:

    """SQLite WAL-backed domain selector memory store with empirical hit/fail Bayesian ranking."""





    def __init__(self, db_path: str = ":memory:") -> None:

        self.db_path = db_path

        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)

        self._init_db()





    def _init_db(self) -> None:

        # [AI_SLOT_START: INIT_SELECTOR_PLAYBOOK_SQLITE]

        cur = self._conn.cursor()

        cur.execute("PRAGMA journal_mode=WAL;")

        cur.execute("PRAGMA synchronous=NORMAL;")

        cur.execute(

            """

            CREATE TABLE IF NOT EXISTS selector_playbook (

                domain TEXT NOT NULL,

                action_key TEXT NOT NULL,

                selector TEXT NOT NULL,

                hit_count INTEGER NOT NULL DEFAULT 0,

                fail_count INTEGER NOT NULL DEFAULT 0,

                last_success_ts REAL NOT NULL DEFAULT 0.0,

                PRIMARY KEY (domain, action_key, selector)

            );

            """

        )

        cur.execute(

            "CREATE INDEX IF NOT EXISTS idx_domain_action ON selector_playbook (domain, action_key);"

        )

        self._conn.commit()

        # [AI_SLOT_END: INIT_SELECTOR_PLAYBOOK_SQLITE]





    def record_outcome(self, domain: str, action_key: str, selector: str, success: bool) -> None:

        # [AI_SLOT_START: RECORD_SELECTOR_OUTCOME]

        sel_clean = (selector or "").strip().lower()
        bare_tags = {"a", "button", "div", "span", "p", "li", "input", "select", "textarea", "form", "section"}
        if not sel_clean or sel_clean in bare_tags:
            return

        hit_inc = 1 if success else 0

        fail_inc = 0 if success else 1

        ts = time.time() if success else 0.0

        self._conn.execute(

            """

            INSERT INTO selector_playbook (domain, action_key, selector, hit_count, fail_count, last_success_ts)

            VALUES (?, ?, ?, ?, ?, ?)

            ON CONFLICT(domain, action_key, selector) DO UPDATE SET

                hit_count = hit_count + excluded.hit_count,

                fail_count = fail_count + excluded.fail_count,

                last_success_ts = CASE WHEN excluded.last_success_ts > 0 THEN excluded.last_success_ts ELSE last_success_ts END;

            """,

            (domain, action_key, selector, hit_inc, fail_inc, ts),

        )

        self._conn.commit()

        # [AI_SLOT_END: RECORD_SELECTOR_OUTCOME]





    def get_best_selector(self, domain: str, action_key: str) -> Optional[str]:

        # [AI_SLOT_START: GET_BEST_RANKED_SELECTOR]

        rows = self._conn.execute(

            "SELECT selector, hit_count, fail_count FROM selector_playbook WHERE domain = ? AND action_key = ?;",

            (domain, action_key),

        ).fetchall()

        if not rows:

            return None

        best_sel: Optional[str] = None

        best_score = -1.0

        for selector, hits, fails in rows:

            score = (float(hits) + 1.0) / float(hits + fails + 2)

            if score > best_score:

                best_score = score

                best_sel = str(selector)

        return best_sel

        # [AI_SLOT_END: GET_BEST_RANKED_SELECTOR]
