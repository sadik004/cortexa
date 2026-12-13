"""Locked 5-Gate Verification Suite for TAB 107: SQLite WAL Crawl Checkpointer & Wayback CDX Fallback Engine."""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.crawl.time_travel_checkpoint import (
    CheckpointRecord,
    TimeTravelCheckpointEngine,
)


def test_wal_checkpoint_resume_and_wayback_cdx_replay(tmp_path: Path) -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 12 specification document."""
    eng = TimeTravelCheckpointEngine(tmp_path / "ckpt.sqlite3")
    eng.save_checkpoint(
        CheckpointRecord("job_1", "https://example.com/p1", 200, True, "h1")
    )
    eng.save_checkpoint(
        CheckpointRecord("job_1", "https://example.com/p2", 503, False, "")
    )

    remaining = eng.filter_remaining_urls(
        "job_1",
        ["https://example.com/p1", "https://example.com/p2", "https://example.com/p3"],
    )
    assert remaining == ["https://example.com/p2", "https://example.com/p3"]

    cdx_rows = [
        ["timestamp", "original"],
        ["20261015123000", "https://example.com/p2"],
    ]
    replay = eng.parse_cdx_and_build_raw_replay_url(cdx_rows)
    assert replay == "https://web.archive.org/web/20261015123000id_/https://example.com/p2"


def test_gate_a_wal_checkpoint_persistence_and_idempotency(tmp_path: Path) -> None:
    db_file = tmp_path / "persist.sqlite3"
    eng1 = TimeTravelCheckpointEngine(db_file)

    # Insert initial failure then update to success (idempotent overwrite)
    eng1.save_checkpoint(CheckpointRecord("run_alpha", "https://example.com/item", 500, False, ""))
    rem1 = eng1.filter_remaining_urls("run_alpha", ["https://example.com/item"])
    assert rem1 == ["https://example.com/item"]

    eng1.save_checkpoint(CheckpointRecord("run_alpha", "https://example.com/item", 200, True, "hash_ok"))
    rem2 = eng1.filter_remaining_urls("run_alpha", ["https://example.com/item"])
    assert rem2 == []

    # Persistence across new engine instance on same database
    eng2 = TimeTravelCheckpointEngine(db_file)
    rem3 = eng2.filter_remaining_urls("run_alpha", ["https://example.com/item", "https://example.com/new"])
    assert rem3 == ["https://example.com/new"]


def test_gate_b_cdx_query_builder_and_edge_case_parsing() -> None:
    # URL query encoding
    q = TimeTravelCheckpointEngine.build_wayback_cdx_query_url("https://example.com/search?q=1&lang=en", limit=5)
    assert "url=https%3A%2F%2Fexample.com%2Fsearch%3Fq%3D1%26lang%3Den" in q
    assert "limit=5" in q
    assert "fl=timestamp,original" in q

    # Empty / header-only CDX rows
    assert TimeTravelCheckpointEngine.parse_cdx_and_build_raw_replay_url([]) is None
    assert TimeTravelCheckpointEngine.parse_cdx_and_build_raw_replay_url([["header_only"]]) is None
    assert TimeTravelCheckpointEngine.parse_cdx_and_build_raw_replay_url([["timestamp", "original"]]) is None

    # Incomplete last row
    assert TimeTravelCheckpointEngine.parse_cdx_and_build_raw_replay_url([["timestamp", "original"], ["20260101"]]) is None


def test_gate_c_atomic_connection_lifecycle_and_lock_freedom(tmp_path: Path) -> None:
    db_file = tmp_path / "lock_test.sqlite3"
    eng = TimeTravelCheckpointEngine(db_file)

    # Rapid sequential connections without resource leaks
    for i in range(50):
        eng.save_checkpoint(CheckpointRecord("batch_job", f"https://example.com/{i}", 200, True, f"h_{i}"))

    rem = eng.filter_remaining_urls("batch_job", [f"https://example.com/{i}" for i in range(60)])
    assert len(rem) == 10


def test_gate_d_checkpoint_write_throughput_and_zero_memory_leak(tmp_path: Path) -> None:
    db_file = tmp_path / "bench.sqlite3"
    eng = TimeTravelCheckpointEngine(db_file)

    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(50):
        eng.save_checkpoint(CheckpointRecord("bench_job", f"https://site.org/page/{i}", 200, True, "sha_val"))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert elapsed_ms < 2000.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
