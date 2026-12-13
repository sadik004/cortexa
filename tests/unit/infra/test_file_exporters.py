"""Locked 5-Gate Verification Suite for TAB 72: O(1) Streaming & Locked Preview Exporter."""
from pathlib import Path
import tempfile
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.infra.file_exporters import StreamingAndPreviewExporter


def test_gate_a_functional_happy_path() -> None:
    rows = [
        {"company": "Acme Corp", "email": "ceo@acme.io", "phone": "+14155550101"},
        {"company": "Beta LLC", "email": "sales@beta.io", "phone": "+14155550102"},
    ]
    prev = StreamingAndPreviewExporter.generate_locked_client_preview(rows, visible_rows=1, max_total_rows=2)
    assert prev[0]["_preview_locked"] is False
    assert prev[0]["email"] == "ceo@acme.io"
    assert prev[1]["_preview_locked"] is True
    assert prev[1]["company"] == "Beta LLC"
    assert prev[1]["email"] == "sa***@beta.io"
    assert prev[1]["phone"].startswith("+1***")


def test_gate_b_edge_case_and_adversarial() -> None:
    assert StreamingAndPreviewExporter.generate_locked_client_preview([], visible_rows=5) == []
    assert StreamingAndPreviewExporter.mask_sensitive_value("") == ""
    assert StreamingAndPreviewExporter.mask_sensitive_value("a@b.co") == "a***@b.co"


def test_gate_c_sota_mathematical_invariant() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        j_path = Path(tmp) / "out.jsonl"
        c_path = Path(tmp) / "out.csv"
        exp = StreamingAndPreviewExporter(j_path, c_path)
        for i in range(10):
            exp.append_record({"id": i, "url": f"https://a.io/{i}"})
        assert exp.records_written == 10
        assert len(j_path.read_text(encoding="utf-8").strip().splitlines()) == 10
        assert len(c_path.read_text(encoding="utf-8").strip().splitlines()) == 11


def test_gate_d_latency_and_memory_leak_guard() -> None:
    sample = [{"company": f"Co_{i}", "email": f"user{i}@domain.com", "price": f"${i}00"} for i in range(60)]
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(200):
        StreamingAndPreviewExporter.generate_locked_client_preview(sample, visible_rows=15, max_total_rows=50)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

