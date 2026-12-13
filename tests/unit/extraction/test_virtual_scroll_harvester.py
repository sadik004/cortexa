"""Locked 5-Gate Verification Suite for TAB 108: Virtualized DOM Grid Incremental Scroll Accumulator."""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.extraction.virtual_scroll_harvester import (
    VirtualScrollHarvester,
    VirtualScrollProgress,
)


def test_virtual_scroll_harvester_accumulates_unmounted_rows_and_stops_on_stale() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 12 specification document."""
    harvester = VirtualScrollHarvester(primary_key_field="sku", max_stale_scrolls=2)

    p1 = harvester.ingest_viewport_batch([{"sku": "A1"}, {"sku": "A2"}, {"sku": "A3"}])
    assert p1.newly_added == 3
    assert p1.should_continue is True

    p2 = harvester.ingest_viewport_batch([{"sku": "A2"}, {"sku": "A3"}, {"sku": "A4"}, {"sku": "A5"}])
    assert p2.newly_added == 2
    assert p2.total_unique_rows == 5

    harvester.ingest_viewport_batch([{"sku": "A4"}, {"sku": "A5"}])
    p_stop = harvester.ingest_viewport_batch([{"sku": "A4"}, {"sku": "A5"}])
    assert p_stop.should_continue is False
    assert [r["sku"] for r in harvester.get_accumulated_rows()] == ["A1", "A2", "A3", "A4", "A5"]


def test_gate_a_primary_key_and_sha256_fallback_keying() -> None:
    harvester = VirtualScrollHarvester(primary_key_field="item_id")

    # Primary key exists
    p1 = harvester.ingest_viewport_batch([{"item_id": 101, "name": "Alpha"}])
    assert p1.newly_added == 1

    # Same primary key with different attributes should be deduped
    p2 = harvester.ingest_viewport_batch([{"item_id": 101, "name": "Alpha Modified"}])
    assert p2.newly_added == 0

    # No primary key -> falls back to SHA-256 canonical json hash
    p3 = harvester.ingest_viewport_batch([{"name": "NoPK1", "val": 10}, {"name": "NoPK2", "val": 20}])
    assert p3.newly_added == 2

    # Exactly identical row without PK is deduped
    p4 = harvester.ingest_viewport_batch([{"name": "NoPK1", "val": 10}])
    assert p4.newly_added == 0


def test_gate_b_empty_viewport_and_stale_termination() -> None:
    harvester = VirtualScrollHarvester(max_stale_scrolls=3)

    # Empty batches increase stale count
    p1 = harvester.ingest_viewport_batch([])
    assert p1.stale_scroll_count == 1
    assert p1.should_continue is True

    p2 = harvester.ingest_viewport_batch([])
    assert p2.stale_scroll_count == 2
    assert p2.should_continue is True

    p3 = harvester.ingest_viewport_batch([])
    assert p3.stale_scroll_count == 3
    assert p3.should_continue is False


def test_gate_c_order_preservation_across_overlapping_batches() -> None:
    harvester = VirtualScrollHarvester(primary_key_field="idx")

    batch1 = [{"idx": 1}, {"idx": 2}, {"idx": 3}]
    batch2 = [{"idx": 3}, {"idx": 4}, {"idx": 5}]
    batch3 = [{"idx": 2}, {"idx": 5}, {"idx": 6}]

    harvester.ingest_viewport_batch(batch1)
    harvester.ingest_viewport_batch(batch2)
    harvester.ingest_viewport_batch(batch3)

    rows = harvester.get_accumulated_rows()
    assert [r["idx"] for r in rows] == [1, 2, 3, 4, 5, 6]


def test_gate_d_ingestion_throughput_and_zero_memory_leak() -> None:
    harvester = VirtualScrollHarvester(primary_key_field="uid", max_stale_scrolls=10)

    tracemalloc.start()
    t0 = time.perf_counter()
    for batch_idx in range(50):
        viewport = [{"uid": f"user_{batch_idx * 10 + i}", "score": i} for i in range(20)]
        _ = harvester.ingest_viewport_batch(viewport)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert elapsed_ms < 150.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
