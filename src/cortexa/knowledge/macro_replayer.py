# File: E:\Cortexa\src\cortexa\knowledge\macro_replayer.py
from __future__ import annotations

import contextlib
import json
from pathlib import Path
import sqlite3
import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Union


@dataclass
class MacroStep:
    action: str                     # goto | click | type | scroll | wait
    selector: str = ""
    value_template: str = ""        # e.g. "{username}" or "500"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ActionMacroStore:
    """Stores and instantiates parameterized AWM browser workflows for 0-token replay."""

    def __init__(self, db_path: Union[str, Path] = "E:/Cortexa/data/cortexa_kb.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kb_action_macros (
                    domain TEXT NOT NULL,
                    macro_name TEXT NOT NULL,
                    steps_json TEXT NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (domain, macro_name)
                );
                """
            )

    def save_macro(self, domain: str, macro_name: str, steps: List[MacroStep]) -> None:
        dom = domain.lower().strip()
        steps_data = [s.to_dict() for s in steps]
        steps_json = json.dumps(steps_data)
        now = time.time()
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO kb_action_macros (domain, macro_name, steps_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(domain, macro_name) DO UPDATE SET
                    steps_json = excluded.steps_json,
                    updated_at = excluded.updated_at;
                """,
                (dom, macro_name, steps_json, now),
            )

    def instantiate_plan(
        self,
        domain: str,
        macro_name: str,
        variables: Optional[Dict[str, Any]] = None,
    ) -> Optional[List[Dict[str, Any]]]:
        dom = domain.lower().strip()
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "SELECT steps_json FROM kb_action_macros WHERE domain = ? AND macro_name = ?;",
                (dom, macro_name),
            )
            row = cur.fetchone()
        if not row:
            return None

        steps = json.loads(row[0])
        var_map = {str(k): str(v) for k, v in (variables or {}).items()}
        plan: List[Dict[str, Any]] = []
        for step in steps:
            val_tmpl = step.get("value_template", "")
            resolved_val = val_tmpl
            for k, v in var_map.items():
                resolved_val = resolved_val.replace(f"{{{k}}}", v)
            plan.append({
                "action": step["action"],
                "selector": step.get("selector", ""),
                "value": resolved_val,
            })
        return plan

