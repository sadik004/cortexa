"""Deterministic Spec-to-Disk Extractor, AST Scanner & Cryptographic SHA-256 Test Locker."""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
from typing import Dict, List


_FENCE = "\x60" * 3
SECTION_BLOCK_RE = re.compile(
    r"###\s+Section\s+(6|7):[^\n]*?\(\x60([^\x60\n]+\.py)\x60\)\s*\n+" + _FENCE + r"python\n(.*?)" + _FENCE,
    re.DOTALL,
)
FORBIDDEN_MOCK_MODULES = {"unittest.mock", "mock", "pytest_mock"}
FORBIDDEN_MOCK_NAMES = {"MagicMock", "AsyncMock", "NonCallableMock", "patch"}


@dataclass(frozen=True)
class MaterializationReport:
    extracted_source_files: List[str]
    extracted_test_files: List[str]
    test_hashes: Dict[str, str]


@dataclass(frozen=True)
class IntegrityAuditReport:
    passed: bool
    violations: List[str] = field(default_factory=list)


class CortexaSpecMaterializerAndLocker:
    """Extracts Section 6 & 7 code blocks verbatim from spec markdown files, locks test SHA-256 hashes, and runs AST audits."""

    def __init__(self, project_root: str | Path) -> None:
        self.project_root = Path(project_root).resolve()
        self.lock_file = self.project_root / "test_locks.json"

    @staticmethod
    def sha256_text(content: str) -> str:
        normalized = content.replace("\r\n", "\n").strip() + "\n"
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    def materialize_from_markdown_text(self, markdown_text: str) -> MaterializationReport:
        src_files: List[str] = []
        test_files: List[str] = []
        test_hashes: Dict[str, str] = {}
        if self.lock_file.exists():
            test_hashes = json.loads(self.lock_file.read_text(encoding="utf-8"))

        for match in SECTION_BLOCK_RE.finditer(markdown_text):
            sec_num, rel_path_str, code_body = (
                match.group(1),
                match.group(2).strip(),
                match.group(3),
            )
            clean_code = code_body.replace("\r\n", "\n").strip() + "\n"
            target_path = self.project_root / rel_path_str
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(clean_code, encoding="utf-8")

            if sec_num == "6":
                src_files.append(rel_path_str)
            else:
                test_files.append(rel_path_str)
                test_hashes[rel_path_str] = self.sha256_text(clean_code)

        self.lock_file.write_text(
            json.dumps(test_hashes, indent=2, sort_keys=True), encoding="utf-8"
        )
        return MaterializationReport(
            extracted_source_files=src_files,
            extracted_test_files=test_files,
            test_hashes=test_hashes,
        )

    def scan_ast_anti_gaming(self, file_path: Path) -> List[str]:
        violations: List[str] = []
        rel = file_path.resolve().relative_to(self.project_root).as_posix()
        try:
            source = file_path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=rel)
        except SyntaxError as exc:
            return [f"[SYNTAX-001] {rel}:{exc.lineno} SyntaxError: {exc.msg}"]

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name in FORBIDDEN_MOCK_MODULES:
                        violations.append(
                            f"[MOCK-001] {rel}:{node.lineno} Forbidden mock import '{alias.name}'"
                        )
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod in FORBIDDEN_MOCK_MODULES:
                    violations.append(
                        f"[MOCK-001] {rel}:{node.lineno} Forbidden mock import from '{mod}'"
                    )
                for alias in node.names:
                    if alias.name in FORBIDDEN_MOCK_NAMES:
                        violations.append(
                            f"[MOCK-001] {rel}:{node.lineno} Forbidden mock symbol '{alias.name}'"
                        )
            elif isinstance(node, ast.ExceptHandler):
                def _is_dummy_stmt(st: ast.stmt) -> bool:
                    if isinstance(st, (ast.Pass, ast.Continue)):
                        return True
                    if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant) and st.value.value is Ellipsis:
                        return True
                    if (
                        isinstance(st, ast.Assign)
                        and len(st.targets) == 1
                        and isinstance(st.targets[0], ast.Name)
                        and st.targets[0].id == "_"
                    ):
                        return True
                    return False

                has_dummy_discard = any(
                    isinstance(st, ast.Assign)
                    and len(st.targets) == 1
                    and isinstance(st.targets[0], ast.Name)
                    and st.targets[0].id == "_"
                    for st in node.body
                )
                if node.body and (
                    all(_is_dummy_stmt(st) for st in node.body)
                    or (has_dummy_discard and all(_is_dummy_stmt(st) or isinstance(st, ast.Return) for st in node.body))
                ):
                    violations.append(
                        f"[SWALLOW-001] {rel}:{node.lineno} Silent or dummy except swallow forbidden"
                    )
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body = [
                    stmt
                    for stmt in node.body
                    if not (
                        isinstance(stmt, ast.Expr)
                        and isinstance(getattr(stmt, "value", None), ast.Constant)
                        and isinstance(stmt.value.value, str)
                    )
                ]
                if len(body) == 1 and isinstance(body[0], ast.Pass):
                    violations.append(
                        f"[STUB-001] {rel}:{node.lineno} Hollow 'pass' stub in '{node.name}'"
                    )
        return violations

    def verify_integrity(self) -> IntegrityAuditReport:
        violations: List[str] = []
        if not self.lock_file.exists():
            return IntegrityAuditReport(
                passed=False, violations=["[LOCK-001] Missing test_locks.json"]
            )

        locks: Dict[str, str] = json.loads(self.lock_file.read_text(encoding="utf-8"))
        for rel_test, expected_hash in sorted(locks.items()):
            tp = self.project_root / rel_test
            if not tp.exists():
                violations.append(f"[LOCK-002] {rel_test} deleted or missing")
                continue
            actual_hash = self.sha256_text(tp.read_text(encoding="utf-8"))
            if actual_hash != expected_hash:
                violations.append(
                    f"[LOCK-003] {rel_test} SHA-256 mismatch (test modification detected)"
                )

        for py_file in sorted(self.project_root.rglob("*.py")):
            if "__pycache__" in py_file.parts:
                continue
            violations.extend(self.scan_ast_anti_gaming(py_file))

        return IntegrityAuditReport(
            passed=(len(violations) == 0),
            violations=violations,
        )

