"""Locked 5-Gate Verification Suite for TAB 95: Cortexa Spec Materializer & Test Locker.

Verifies Deterministic Spec-to-Disk Extractor, AST Scanner & Cryptographic SHA-256 Test Locker.
"""
from __future__ import annotations

import json
from pathlib import Path
import time
import tracemalloc

import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.core.spec_materializer import (
    CortexaSpecMaterializerAndLocker,
    IntegrityAuditReport,
    MaterializationReport,
)


def test_spec_materializer_extracts_locks_and_catches_modifications(
    tmp_path: Path,
) -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 10 specification document."""
    fence = "\x60" * 3
    sample_spec = (
        "### Section 6: Complete Production Implementation (\x60src/cortexa/demo_mod.py\x60)\n"
        + fence + "python\n"
        "def add_values(a: int, b: int) -> int:\n"
        "    return a + b\n"
        + fence + "\n\n"
        "### Section 7: Locked Pytest Verification Suite (\x60tests/unit/test_demo_mod.py\x60)\n"
        + fence + "python\n"
        "from cortexa.demo_mod import add_values\n\n"
        "def test_add() -> None:\n"
        "    assert add_values(2, 3) == 5\n"
        + fence + "\n"
    )
    locker = CortexaSpecMaterializerAndLocker(project_root=tmp_path)
    report = locker.materialize_from_markdown_text(sample_spec)
    assert report.extracted_source_files == ["src/cortexa/demo_mod.py"]
    assert report.extracted_test_files == ["tests/unit/test_demo_mod.py"]

    audit_clean = locker.verify_integrity()
    assert audit_clean.passed is True

    test_file = tmp_path / "tests/unit/test_demo_mod.py"
    test_file.write_text("def test_add() -> None:\n    assert True\n", encoding="utf-8")
    audit_tampered = locker.verify_integrity()
    assert audit_tampered.passed is False
    assert any("LOCK-003" in v for v in audit_tampered.violations)

    locker.materialize_from_markdown_text(sample_spec)
    src_file = tmp_path / "src/cortexa/demo_mod.py"
    src_file.write_text(
        "def add_values(a: int, b: int) -> int:\n"
        "    try:\n"
        "        return a + b\n"
        "    except Exception:\n"
        "        pass\n",
        encoding="utf-8",
    )
    audit_swallow = locker.verify_integrity()
    assert audit_swallow.passed is False
    assert any("SWALLOW-001" in v for v in audit_swallow.violations)


def test_gate_a_functional_happy_path(tmp_path: Path) -> None:
    """Gate A: Validates spec extraction, test lock generation, and tamper detection."""
    fence = "\x60" * 3
    sample_spec = (
        "### Section 6: Complete Production Implementation (\x60src/cortexa/demo_mod.py\x60)\n"
        + fence + "python\n"
        "def add_values(a: int, b: int) -> int:\n"
        "    return a + b\n"
        + fence + "\n\n"
        "### Section 7: Locked Pytest Verification Suite (\x60tests/unit/test_demo_mod.py\x60)\n"
        + fence + "python\n"
        "from cortexa.demo_mod import add_values\n\n"
        "def test_add() -> None:\n"
        "    assert add_values(2, 3) == 5\n"
        + fence + "\n"
    )
    locker = CortexaSpecMaterializerAndLocker(project_root=tmp_path)
    report = locker.materialize_from_markdown_text(sample_spec)
    assert report.extracted_source_files == ["src/cortexa/demo_mod.py"]
    assert report.extracted_test_files == ["tests/unit/test_demo_mod.py"]

    audit_clean = locker.verify_integrity()
    assert audit_clean.passed is True

    test_file = tmp_path / "tests/unit/test_demo_mod.py"
    test_file.write_text("def test_add() -> None:\n    assert True\n", encoding="utf-8")
    audit_tampered = locker.verify_integrity()
    assert audit_tampered.passed is False
    assert any("LOCK-003" in v for v in audit_tampered.violations)

    locker.materialize_from_markdown_text(sample_spec)
    src_file = tmp_path / "src/cortexa/demo_mod.py"
    src_file.write_text(
        "def add_values(a: int, b: int) -> int:\n"
        "    try:\n"
        "        return a + b\n"
        "    except Exception:\n"
        "        pass\n",
        encoding="utf-8",
    )
    audit_swallow = locker.verify_integrity()
    assert audit_swallow.passed is False
    assert any("SWALLOW-001" in v for v in audit_swallow.violations)


def test_gate_b_edge_case_and_adversarial(tmp_path: Path) -> None:
    """Gate B: Tests missing locks, deleted test files, syntax errors, mock detection, and stubs."""
    locker = CortexaSpecMaterializerAndLocker(project_root=tmp_path)

    # Missing lock file
    res_nolock = locker.verify_integrity()
    assert res_nolock.passed is False
    assert any("LOCK-001" in v for v in res_nolock.violations)

    # Deleted test file
    lock_file = tmp_path / "test_locks.json"
    lock_file.write_text(json.dumps({"tests/unit/test_missing.py": "abc123hash"}), encoding="utf-8")
    res_deleted = locker.verify_integrity()
    assert res_deleted.passed is False
    assert any("LOCK-002" in v for v in res_deleted.violations)

    # Syntax error detection
    py_bad = tmp_path / "src/cortexa/broken.py"
    py_bad.parent.mkdir(parents=True, exist_ok=True)
    py_bad.write_text("def broken_syntax(:", encoding="utf-8")
    violations = locker.scan_ast_anti_gaming(py_bad)
    assert any("SYNTAX-001" in v for v in violations)

    # Forbidden mock import detection
    py_mock = tmp_path / "src/cortexa/mocked.py"
    py_mock.write_text("from unittest.mock import MagicMock\n", encoding="utf-8")
    v_mock = locker.scan_ast_anti_gaming(py_mock)
    assert any("MOCK-001" in v for v in v_mock)

    # Hollow pass stub detection
    py_stub = tmp_path / "src/cortexa/stub.py"
    py_stub.write_text('def stub_fn():\n    """Docstring."""\n    pass\n', encoding="utf-8")
    v_stub = locker.scan_ast_anti_gaming(py_stub)
    assert any("STUB-001" in v for v in v_stub)


def test_gate_c_sota_mathematical_invariant(tmp_path: Path) -> None:
    """Gate C: Verifies LF/CRLF normalization invariant and test lock ordering determinism."""
    text_unix = "line1\nline2\nline3\n"
    text_windows = "line1\r\nline2\r\nline3\r\n"

    # Invariant 1: LF and CRLF produce identical SHA-256 hash
    hash_unix = CortexaSpecMaterializerAndLocker.sha256_text(text_unix)
    hash_windows = CortexaSpecMaterializerAndLocker.sha256_text(text_windows)
    assert hash_unix == hash_windows

    # Invariant 2: test_locks.json keys are strictly alphabetically sorted
    fence = "\x60" * 3
    multi_spec = (
        "### Section 7: Locked Pytest Verification Suite (\x60tests/unit/test_z.py\x60)\n"
        + fence + "python\ndef test_z(): assert True\n" + fence + "\n\n"
        "### Section 7: Locked Pytest Verification Suite (\x60tests/unit/test_a.py\x60)\n"
        + fence + "python\ndef test_a(): assert True\n" + fence + "\n"
    )
    locker = CortexaSpecMaterializerAndLocker(project_root=tmp_path)
    locker.materialize_from_markdown_text(multi_spec)

    lock_content = (tmp_path / "test_locks.json").read_text(encoding="utf-8")
    parsed_keys = list(json.loads(lock_content).keys())
    assert parsed_keys == ["tests/unit/test_a.py", "tests/unit/test_z.py"]


def test_gate_d_latency_and_memory_leak_guard(tmp_path: Path) -> None:
    """Gate D: Enforces sub-200ms latency across 1,000 hashes and 100 AST scans."""
    locker = CortexaSpecMaterializerAndLocker(project_root=tmp_path)
    test_file = tmp_path / "sample.py"
    test_file.write_text("def fast_fn(x: int) -> int:\n    return x * 2\n", encoding="utf-8")

    tracemalloc.start()
    snapshot_before = tracemalloc.take_snapshot()
    start_time = time.perf_counter()

    for i in range(1000):
        _ = locker.sha256_text(f"text block content {i}")

    for _ in range(100):
        _ = locker.scan_ast_anti_gaming(test_file)

    elapsed = time.perf_counter() - start_time
    snapshot_after = tracemalloc.take_snapshot()
    tracemalloc.stop()

    assert elapsed < 0.20, f"Execution too slow: {elapsed:.4f}s >= 0.20s"

    stats = snapshot_after.compare_to(snapshot_before, "lineno")
    net_allocated = sum(s.size_diff for s in stats if s.size_diff > 0)
    assert net_allocated < 1_500_000, f"Excess memory usage: {net_allocated} bytes"


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    """Gate E: Validates AST hygiene, zero stubs, zero forbidden mock usage across codebase."""
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
