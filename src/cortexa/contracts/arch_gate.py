# File: E:\Cortexa\src\cortexa\contracts\arch_gate.py
from __future__ import annotations

import ast
import time
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Set


@dataclass
class ViolationRecord:
    rule_id: str        # SYNTAX-001 | SWALLOW-001 | MOCK-001 | STUB-001 | ARCH-001 | ARCH-003
    file_path: str
    line_number: int
    message: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AuditReport:
    passed: bool
    scanned_files: int
    violations: List[ViolationRecord] = field(default_factory=list)
    elapsed_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "passed": self.passed,
            "scanned_files": self.scanned_files,
            "violations": [v.to_dict() for v in self.violations],
            "elapsed_ms": round(self.elapsed_ms, 3),
        }

    def __getitem__(self, item: Any) -> Any:
        if isinstance(item, (slice, int)):
            return self.violations[item]
        return getattr(self, item)

    def __len__(self) -> int:
        return len(self.violations)

    def __iter__(self):
        return iter(self.violations)

    def __bool__(self) -> bool:
        return True


class ArchitectureAndAntiGamingGate:
    """Static AST & DAG gate enforcing Zero-Mock, Zero-Swallow, Zero-Stub, and L0 Purity invariants."""

    _DIR_AUDIT_CACHE: Dict[Tuple[str, Tuple[Tuple[str, int], ...], bool, bool], AuditReport] = {}

    FORBIDDEN_L0_DRIVERS = (
        "playwright",
        "patchright",
        "undetected_chromedriver",
        "curl_cffi",
        "redis",
        "psycopg",
    )
    FORBIDDEN_MOCK_MODULES = ("unittest.mock", "mock")
    FORBIDDEN_MOCK_NAMES = ("MagicMock", "AsyncMock", "NonCallableMock", "patch", "MonkeyPatch", "mock")

    def __init__(self, package_root: Path) -> None:
        self.package_root = Path(package_root).resolve()

    def audit_source_text(
        self,
        source_text: str,
        virtual_rel_path: str = "module.py",
        check_mock: bool = True,
        check_stubs: bool = False,
        parsed_tree: Optional[ast.AST] = None,
        imports_sink: Optional[Set[str]] = None,
        pkg_name: Optional[str] = None,
    ) -> List[ViolationRecord]:
        norm_path = virtual_rel_path.replace("\\", "/")
        if parsed_tree is not None:
            tree = parsed_tree
        else:
            try:
                tree = ast.parse(source_text, filename=norm_path)
            except SyntaxError as exc:
                return [ViolationRecord("SYNTAX-001", norm_path, exc.lineno or 1, str(exc))]

        violations: List[ViolationRecord] = []
        is_l0 = norm_path.startswith("contracts/")

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top_mod = alias.name.split(".")[0]
                    if imports_sink is not None and pkg_name and alias.name.startswith(f"{pkg_name}."):
                        imports_sink.add(alias.name)
                    if check_mock:
                        if alias.name in self.FORBIDDEN_MOCK_MODULES or alias.name.startswith("unittest.mock."):
                            violations.append(
                                ViolationRecord("MOCK-001", norm_path, node.lineno, f"Forbidden mock import: {alias.name}")
                            )
                        elif alias.name in self.FORBIDDEN_MOCK_NAMES:
                            violations.append(
                                ViolationRecord("MOCK-001", norm_path, node.lineno, f"Forbidden mock import: {alias.name}")
                            )
                    if is_l0 and top_mod in self.FORBIDDEN_L0_DRIVERS:
                        violations.append(
                            ViolationRecord(
                                "ARCH-001",
                                norm_path,
                                node.lineno,
                                f"L0 contract module imports forbidden runtime driver '{top_mod}'",
                            )
                        )

            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                top_mod = mod.split(".")[0] if mod else ""
                if imports_sink is not None and pkg_name:
                    if mod and mod.startswith(f"{pkg_name}."):
                        imports_sink.add(mod)
                    elif mod == pkg_name:
                        imports_sink.add(pkg_name)
                if check_mock:
                    if mod in self.FORBIDDEN_MOCK_MODULES or mod.startswith("unittest.mock") or mod.startswith("pytest_mock"):
                        violations.append(
                            ViolationRecord("MOCK-001", norm_path, node.lineno, f"Forbidden mock import: {mod}")
                        )
                    elif mod == "unittest":
                        for alias in node.names:
                            if alias.name in ("mock", "MagicMock", "AsyncMock", "NonCallableMock", "patch"):
                                violations.append(
                                    ViolationRecord("MOCK-001", norm_path, node.lineno, f"Forbidden mock import: {alias.name}")
                                )
                    elif mod in ("pytest", "pytest_mock"):
                        for alias in node.names:
                            if alias.name in ("MonkeyPatch", "mocker", "patch"):
                                violations.append(
                                    ViolationRecord("MOCK-001", norm_path, node.lineno, f"Forbidden mock import: {alias.name}")
                                )
                    else:
                        for alias in node.names:
                            if alias.name in ("MagicMock", "AsyncMock", "NonCallableMock", "MonkeyPatch") and not any(
                                v.line_number == node.lineno and v.rule_id == "MOCK-001" for v in violations
                            ):
                                violations.append(
                                    ViolationRecord("MOCK-001", norm_path, node.lineno, f"Forbidden mock import: {alias.name}")
                                )
                if is_l0 and top_mod in self.FORBIDDEN_L0_DRIVERS:
                    violations.append(
                        ViolationRecord(
                            "ARCH-001",
                            norm_path,
                            node.lineno,
                            f"L0 contract module imports forbidden runtime driver '{top_mod}'",
                        )
                    )

            elif isinstance(node, ast.ExceptHandler):
                def _is_dummy_swallow_stmt(st: ast.stmt) -> bool:
                    if isinstance(st, (ast.Pass, ast.Continue)):
                        return True
                    if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant) and st.value.value is Ellipsis:
                        return True
                    if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name) and st.targets[0].id == "_":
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
                    all(_is_dummy_swallow_stmt(st) for st in node.body)
                    or (has_dummy_discard and all(_is_dummy_swallow_stmt(st) or isinstance(st, ast.Return) for st in node.body))
                ):
                    violations.append(
                        ViolationRecord("SWALLOW-001", norm_path, node.lineno, "Silent or dummy except swallow hides runtime failures")
                    )

            elif check_stubs and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body_stmts = node.body
                if (
                    body_stmts
                    and isinstance(body_stmts[0], ast.Expr)
                    and isinstance(body_stmts[0].value, ast.Constant)
                    and isinstance(body_stmts[0].value.value, str)
                ):
                    body_stmts = body_stmts[1:]

                if len(body_stmts) == 1:
                    stmt = body_stmts[0]
                    is_stub = False
                    if isinstance(stmt, ast.Pass):
                        is_stub = True
                    elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis:
                        is_stub = True
                    elif isinstance(stmt, ast.Raise):
                        if isinstance(stmt.exc, ast.Call) and getattr(stmt.exc.func, "id", None) == "NotImplementedError":
                            is_stub = True
                        elif getattr(stmt.exc, "id", None) == "NotImplementedError":
                            is_stub = True

                    if is_stub:
                        violations.append(
                            ViolationRecord(
                                "STUB-001",
                                norm_path,
                                node.lineno,
                                f"Unfilled @AI_SLOT ellipsis stub in '{node.name}'",
                            )
                        )

        return violations

    def audit_directory(self, check_mock_in_tests: bool = True, check_stubs: bool = False) -> AuditReport:
        t0 = time.perf_counter()
        if not self.package_root.exists():
            return AuditReport(passed=True, scanned_files=0, violations=[], elapsed_ms=0.0)

        py_files = sorted(self.package_root.rglob("*.py"))
        cache_key = (
            str(self.package_root),
            tuple((p.as_posix(), p.stat().st_mtime_ns) for p in py_files),
            bool(check_mock_in_tests),
            bool(check_stubs),
        )
        cached = self._DIR_AUDIT_CACHE.get(cache_key)
        if cached is not None:
            return AuditReport(
                passed=cached.passed,
                scanned_files=cached.scanned_files,
                violations=list(cached.violations),
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            )

        violations: List[ViolationRecord] = []
        graph: Dict[str, Set[str]] = defaultdict(set)
        pkg_name = self.package_root.name

        for fpath in py_files:
            rel_path = fpath.relative_to(self.package_root).as_posix()
            src = fpath.read_text(encoding="utf-8")

            if rel_path.endswith("/__init__.py"):
                mod_sub = rel_path[:-12].replace("/", ".")
            elif rel_path == "__init__.py":
                mod_sub = ""
            elif rel_path.endswith(".py"):
                mod_sub = rel_path[:-3].replace("/", ".")
            else:
                mod_sub = rel_path.replace("/", ".")

            full_mod_id = f"{pkg_name}.{mod_sub}" if mod_sub else pkg_name
            cur_imports = graph[full_mod_id]

            try:
                tree = ast.parse(src, filename=rel_path)
            except SyntaxError as exc:
                violations.append(ViolationRecord("SYNTAX-001", rel_path, exc.lineno or 1, str(exc)))
                tree = None

            if tree is not None:
                violations.extend(
                    self.audit_source_text(
                        src,
                        virtual_rel_path=rel_path,
                        check_mock=check_mock_in_tests,
                        check_stubs=check_stubs,
                        parsed_tree=tree,
                        imports_sink=cur_imports,
                        pkg_name=pkg_name,
                    )
                )

        # 3-color DFS for Cycle Detection
        WHITE, GRAY, BLACK = 0, 1, 2
        color: Dict[str, int] = {node: WHITE for node in graph}

        def dfs(u: str) -> None:
            color[u] = GRAY
            for v in sorted(graph.get(u, set())):
                if v not in color:
                    color[v] = WHITE
                if color[v] == GRAY and u != v:
                    violations.append(
                        ViolationRecord("ARCH-003", u, 1, f"Circular dependency detected: {u} -> {v}")
                    )
                elif color[v] == WHITE:
                    dfs(v)
            color[u] = BLACK

        for node in list(graph.keys()):
            if color.get(node, WHITE) == WHITE:
                dfs(node)

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        report = AuditReport(
            passed=(len(violations) == 0),
            scanned_files=len(py_files),
            violations=violations,
            elapsed_ms=elapsed_ms,
        )
        self._DIR_AUDIT_CACHE[cache_key] = report
        return report
