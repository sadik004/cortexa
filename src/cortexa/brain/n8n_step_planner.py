"""L1 deterministic UI step planner and SQLite WAL self-healing selector memory."""

from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

from cortexa.contracts.n8n_ui_models import (
    HumanStepKind,
    N8nNodeBuildSpec,
    N8nWireEdgeSpec,
    assert_safe_subpath,
    resolve_state_dir,
    utc_now_iso,
    validate_non_skeleton_node,
)
from cortexa.contracts.sanitized_logger import SanitizedLogFormatter

_EXTRA_SECRET_PATTERNS = (
    (re.compile(r"Bearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE), "Bearer [REDACTED]"),
    (re.compile(r"sk-[A-Za-z0-9_\-]{8,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"Cookie:\s*[^\r\n;]+", re.IGNORECASE), "Cookie: [REDACTED]"),
    (
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
)


class N8nStepPlanner:
    """Validates non-skeleton invariants and compiles node specs into human UI steps."""

    def validate_plan(
        self,
        nodes: Sequence[N8nNodeBuildSpec],
        extra_edges: Sequence[N8nWireEdgeSpec] = (),
    ) -> List[str]:
        """Validate uniqueness, parent references, extra edges, and anti-skeleton rules."""
        violations: List[str] = []
        if not nodes:
            return ["EMPTY_WORKFLOW_PLAN"]

        seen_names: set[str] = set()
        for spec in nodes:
            if spec.display_name in seen_names:
                violations.append(f"DUPLICATE_NODE_NAME:{spec.display_name}")
            else:
                seen_names.add(spec.display_name)
            violations.extend(validate_non_skeleton_node(spec))

        placed: set[str] = set()
        for spec in nodes:
            if spec.parent_node_name is not None:
                if spec.parent_node_name not in seen_names:
                    violations.append(
                        f"MISSING_PARENT_NODE:{spec.display_name}<-{spec.parent_node_name}"
                    )
                elif spec.parent_node_name not in placed:
                    violations.append(
                        f"PARENT_NOT_YET_PLACED:{spec.display_name}<-{spec.parent_node_name}"
                    )
            placed.add(spec.display_name)

        for edge in extra_edges:
            if edge.source_node not in seen_names:
                violations.append(f"MISSING_EDGE_SOURCE:{edge.source_node}")
            if edge.target_node not in seen_names:
                violations.append(f"MISSING_EDGE_TARGET:{edge.target_node}")

        return violations

    def compile_steps(
        self,
        nodes: Sequence[N8nNodeBuildSpec],
        extra_edges: Sequence[N8nWireEdgeSpec] = (),
    ) -> List[Tuple[HumanStepKind, Any]]:
        """Compile validated node and wire specs into ordered atomic UI steps."""
        violations = self.validate_plan(nodes, extra_edges)
        if violations:
            raise ValueError(f"INVALID_N8N_PLAN: {'; '.join(violations)}")

        steps: List[Tuple[HumanStepKind, Any]] = []
        for spec in nodes:
            steps.append((HumanStepKind.ADD_NODE, spec))
            if spec.parameters:
                steps.append((HumanStepKind.CONFIGURE_NDV, spec))

        for edge in extra_edges:
            steps.append((HumanStepKind.DRAG_WIRE, edge))

        steps.append((HumanStepKind.SAVE_VERIFY, "workflow_final"))
        return steps


class N8nSelfHealMemory:
    """SQLite WAL selector playbook and sanitized lesson log under .aci/."""

    def __init__(self, state_dir: Optional[str | Path] = None) -> None:
        self._state_dir = resolve_state_dir(state_dir)
        self._state_dir.mkdir(parents=True, exist_ok=True)
        self._db_path = assert_safe_subpath(
            self._state_dir, self._state_dir / "skills.db"
        )
        self._memory_md_path = assert_safe_subpath(
            self._state_dir, self._state_dir / "METAS_MEMORY.md"
        )
        self._sanitizer = SanitizedLogFormatter()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS n8n_ui_selectors (
                    n8n_version TEXT NOT NULL,
                    step_key TEXT NOT NULL,
                    selector TEXT NOT NULL,
                    hit_count INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (n8n_version, step_key)
                )
                """
            )
            conn.commit()

    def _scrub(self, text: str) -> str:
        cleaned = self._sanitizer.sanitize_message(str(text))
        for pattern, replacement in _EXTRA_SECRET_PATTERNS:
            cleaned = pattern.sub(replacement, cleaned)
        return cleaned

    def record_healed_selector(
        self, n8n_version: str, step_key: str, selector: str
    ) -> None:
        """Upsert a verified healed DOM selector for (n8n_version, step_key)."""
        safe_ver = self._scrub(n8n_version).strip() or "unknown"
        safe_key = self._scrub(step_key).strip()
        safe_sel = self._scrub(selector).strip()
        if not safe_key or not safe_sel:
            raise ValueError("step_key and selector must be non-empty")

        now_iso = utc_now_iso()
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO n8n_ui_selectors
                    (n8n_version, step_key, selector, hit_count, updated_at)
                VALUES (?, ?, ?, 1, ?)
                ON CONFLICT(n8n_version, step_key) DO UPDATE SET
                    selector = excluded.selector,
                    hit_count = n8n_ui_selectors.hit_count + 1,
                    updated_at = excluded.updated_at
                """,
                (safe_ver, safe_key, safe_sel, now_iso),
            )
            conn.commit()

    def recall_selector(self, n8n_version: str, step_key: str) -> Optional[str]:
        """Recall the highest-confidence selector for (n8n_version, step_key)."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT selector FROM n8n_ui_selectors
                WHERE n8n_version = ? AND step_key = ?
                """,
                (n8n_version, step_key),
            ).fetchone()
            if row is not None:
                return str(row[0])

            fallback = conn.execute(
                """
                SELECT selector FROM n8n_ui_selectors
                WHERE step_key = ?
                ORDER BY hit_count DESC, updated_at DESC
                LIMIT 1
                """,
                (step_key,),
            ).fetchone()
            return str(fallback[0]) if fallback is not None else None

    def record_ui_lesson(
        self, ticket_id: str, step_key: str, diagnosis: str, fix_applied: str
    ) -> Path:
        """Append a sanitized UI obstacle diagnosis & fix to METAS_MEMORY.md."""
        line = (
            f"- [{utc_now_iso()}] `{self._scrub(ticket_id)}` "
            f"**{self._scrub(step_key)}** — Diagnosis: {self._scrub(diagnosis)} "
            f"| Fix: {self._scrub(fix_applied)}\n"
        )
        if not self._memory_md_path.exists():
            self._memory_md_path.write_text(
                "# Cortexa-n8n UI Self-Heal Memory\n\n", encoding="utf-8"
            )
        with self._memory_md_path.open("a", encoding="utf-8") as handle:
            handle.write(line)
        return self._memory_md_path
