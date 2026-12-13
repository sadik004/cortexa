from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.extraction.multi_format_exporter import MultiFormatAnalyticalExporter





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/extraction/multi_format_exporter.py").read_text(encoding="utf-8"),

        virtual_rel_path="extraction/multi_format_exporter.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/extraction/multi_format_exporter.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['EDGARPointInTimeAligner', 'MultiFormatAnalyticalExporter']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/extraction/multi_format_exporter.py: {missing_syms}"





def test_gate_b_ndjson_streaming(tmp_path: Path) -> None:

    exporter = MultiFormatAnalyticalExporter()

    p = tmp_path / "out.ndjson"

    data = [{"a": i} for i in range(10)]

    cnt = exporter.export_ndjson(data, str(p))

    assert cnt == 10

    assert len(p.read_text(encoding="utf-8").strip().splitlines()) == 10





def test_gate_c_zero_mock_csv_export(tmp_path: Path) -> None:

    exporter = MultiFormatAnalyticalExporter()

    p = tmp_path / "out.csv"

    data = [{"col1": "val1", "col2": "val2"}]

    cnt = exporter.export_csv(data, str(p))

    assert cnt == 1

    assert "col1,col2" in p.read_text(encoding="utf-8")





def test_gate_d_boundary_empty_records(tmp_path: Path) -> None:

    exporter = MultiFormatAnalyticalExporter()

    p = tmp_path / "empty.ndjson"

    cnt = exporter.export_ndjson([], str(p))

    assert cnt == 0





def test_gate_e_ast_anti_gaming_and_latency(tmp_path: Path) -> None:

    exporter = MultiFormatAnalyticalExporter()

    p = tmp_path / "bench.ndjson"

    data = [{"k": v} for v in range(1000)]

    t0 = time.perf_counter()

    exporter.export_ndjson(data, str(p))

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 20.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
