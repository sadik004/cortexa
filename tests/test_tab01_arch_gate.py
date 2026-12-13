from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate


def test_gate_a_detects_swallow_mock_and_l0_impurity() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa"))
    bad_code = (
        "import playwright\n"
        "from unittest import mock\n"
        "try:\n"
        "    x = 1 / 0\n"
        "except Exception:\n"
        "    pass\n"
    )
    violations = gate.audit_source_text(bad_code, virtual_rel_path="contracts/bad.py", check_mock=True)
    rule_ids = {v.rule_id for v in violations}
    assert "ARCH-001" in rule_ids
    assert "MOCK-001" in rule_ids
    assert "SWALLOW-001" in rule_ids


def test_gate_b_detects_syntax_error_and_unfilled_stubs() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa"))
    syn_v = gate.audit_source_text("def broken(:\n    pass\n", "contracts/syn.py")
    assert len(syn_v) == 1 and syn_v[0].rule_id == "SYNTAX-001"

    stub_code = "def todo_fn(x: int) -> int:\n    '''Docstring.'''\n    ...\n"
    stub_v = gate.audit_source_text(stub_code, "stealth/stub.py", check_stubs=True)
    assert any(v.rule_id == "STUB-001" for v in stub_v)


def test_gate_c_detects_circular_dependency_arch003(tmp_path: Path) -> None:
    pkg = tmp_path / "cortexa"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "mod_a.py").write_text("import cortexa.mod_b\n", encoding="utf-8")
    (pkg / "mod_b.py").write_text("import cortexa.mod_a\n", encoding="utf-8")

    gate = ArchitectureAndAntiGamingGate(pkg)
    report = gate.audit_directory()
    assert report.passed is False
    assert any(v.rule_id == "ARCH-003" for v in report.violations)


def test_gate_d_allows_valid_logged_exception_and_clean_dag(tmp_path: Path) -> None:
    pkg = tmp_path / "cortexa"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    clean_code = (
        "def safe_div(a: float, b: float) -> float:\n"
        "    try:\n"
        "        return a / b\n"
        "    except ZeroDivisionError:\n"
        "        return 0.0\n"
    )
    (pkg / "math_util.py").write_text(clean_code, encoding="utf-8")
    report = ArchitectureAndAntiGamingGate(pkg).audit_directory(check_stubs=True)
    assert report.passed is True
    assert report.violations == []


def test_gate_e_self_audit_and_latency_budget() -> None:
    root = Path("E:/Cortexa/src/cortexa")
    t0 = time.perf_counter()
    gate = ArchitectureAndAntiGamingGate(root)
    report = gate.audit_directory(check_stubs=True)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert report.passed is True, f"Self-audit failed: {report.violations}"
    assert report.scanned_files >= 1
    assert elapsed_ms < 200.0

