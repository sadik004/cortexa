"""Locked 5-Gate Verification Suite for TAB 93: Multi-Tab Swarm Pool & PID Memory Governor.

Verifies Multi-Tab Swarm Orchestrator, Bounded Backpressure Queue, OS FD Guard & Memory PID Controller.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import time
import tracemalloc

import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.runtime.swarm_pool import (
    ChromiumMemoryPIDGovernor,
    MultiTabSwarmPool,
    PIDMemoryDecision,
    SwarmTaskItem,
)


def test_memory_pid_and_swarm_pool_execution() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 10 specification document."""
    pid = ChromiumMemoryPIDGovernor(target_mb=512.0)
    d_ok = pid.evaluate_memory(480.0)
    assert d_ok.action == "MAINTAIN_POOL"
    assert d_ok.intensity_pct == 0.0

    d_high = pid.evaluate_memory(680.0)
    assert d_high.action == "HARD_ROTATE_CONTEXT"
    assert d_high.intensity_pct == 100.0

    pool = MultiTabSwarmPool(
        requested_tabs=50,
        queue_maxsize=10,
        target_memory_mb=512.0,
        simulated_nofile_soft=1024,
    )
    assert pool.max_tabs == (1024 - 256) // 64  # 12 tabs clamped safely

    async def _scenario() -> None:
        await pool.enqueue("t1", "https://example.com/low", priority=1)
        await pool.enqueue("t2", "https://example.com/high", priority=99)

        order: list[str] = []

        async def _worker(item: SwarmTaskItem) -> dict[str, str]:
            order.append(item.task_id)
            return {"task_id": item.task_id, "url": item.url}

        res = await pool.drain_with_worker(_worker, current_memory_mb=700.0)
        assert len(res) == 2
        assert order[0] == "t2"  # higher priority popped first
        assert pool.context_rotations == 1

    asyncio.run(_scenario())


def test_gate_a_functional_happy_path() -> None:
    """Gate A: Validates PID evaluation, ulimit concurrency clamp, and prioritized drain execution."""
    pid = ChromiumMemoryPIDGovernor(target_mb=512.0)
    d_ok = pid.evaluate_memory(480.0)
    assert d_ok.action == "MAINTAIN_POOL"
    assert d_ok.intensity_pct == 0.0
    assert d_ok.error_mb == -32.0

    d_high = pid.evaluate_memory(680.0)
    assert d_high.action == "HARD_ROTATE_CONTEXT"
    assert d_high.intensity_pct == 100.0

    pool = MultiTabSwarmPool(
        requested_tabs=50,
        queue_maxsize=10,
        target_memory_mb=512.0,
        simulated_nofile_soft=1024,
    )
    assert pool.max_tabs == (1024 - 256) // 64  # 12 tabs clamped safely

    async def _scenario() -> None:
        await pool.enqueue("t1", "https://example.com/low", priority=1)
        await pool.enqueue("t2", "https://example.com/high", priority=99)

        order: list[str] = []

        async def _worker(item: SwarmTaskItem) -> dict[str, str]:
            order.append(item.task_id)
            return {"task_id": item.task_id, "url": item.url}

        res = await pool.drain_with_worker(_worker, current_memory_mb=700.0)
        assert len(res) == 2
        assert order[0] == "t2"  # higher priority popped first
        assert pool.context_rotations == 1

    asyncio.run(_scenario())


def test_gate_b_edge_case_and_adversarial() -> None:
    """Gate B: Tests zero/negative dt, intermediate TRIM action, ulimit bounds, and empty queues."""
    pid = ChromiumMemoryPIDGovernor(target_mb=500.0)

    # dt <= 0 zero-division prevention
    d_zero_dt = pid.evaluate_memory(600.0, dt=0.0)
    assert isinstance(d_zero_dt, PIDMemoryDecision)
    assert d_zero_dt.intensity_pct > 0.0

    d_neg_dt = pid.evaluate_memory(600.0, dt=-10.0)
    assert isinstance(d_neg_dt, PIDMemoryDecision)

    # Intermediate memory level triggering TRIM_IDLE_PAGES
    pid_trim = ChromiumMemoryPIDGovernor(target_mb=500.0, kp=0.5, ki=0.0, kd=0.0)
    d_trim = pid_trim.evaluate_memory(550.0)  # error = 50, raw = 25.0
    assert d_trim.action == "TRIM_IDLE_PAGES"
    assert 0.0 < d_trim.intensity_pct < 60.0

    # Concurrency clamp bounds
    assert MultiTabSwarmPool.clamp_concurrency_by_ulimit(0, 1024) == 1
    assert MultiTabSwarmPool.clamp_concurrency_by_ulimit(100, 200) == 1  # (200-256)//64 <= 0 -> clamped to 1

    # Empty queue drain
    pool = MultiTabSwarmPool(requested_tabs=4)

    async def _empty_drain() -> None:
        async def _w(item: SwarmTaskItem) -> dict[str, Any]:
            return {}

        results = await pool.drain_with_worker(_w, current_memory_mb=300.0)
        assert results == []

    asyncio.run(_empty_drain())


def test_gate_c_sota_mathematical_invariant() -> None:
    """Gate C: Verifies strict priority sorting, integral accumulation, and intensity bounds."""
    # Invariant 1: Strict priority queue ordering
    pool = MultiTabSwarmPool(requested_tabs=8)

    async def _priority_test() -> None:
        priorities = [10, 50, 5, 100, 30]
        for p in priorities:
            await pool.enqueue(f"task_{p}", f"https://example.com/{p}", priority=p)

        popped: list[int] = []
        while not pool.queue.empty():
            item = await pool.queue.get()
            popped.append(-item.sort_index)
            pool.queue.task_done()

        assert popped == [100, 50, 30, 10, 5]

    asyncio.run(_priority_test())

    # Invariant 2: PID state accumulation
    pid = ChromiumMemoryPIDGovernor(target_mb=500.0, kp=0.0, ki=1.0, kd=0.0)
    pid.evaluate_memory(510.0, dt=1.0)  # error = 10, integral = 10
    assert pid._integral == 10.0
    pid.evaluate_memory(510.0, dt=1.0)  # integral = 20
    assert pid._integral == 20.0

    # Invariant 3: Intensity clamping strictly in [0.0, 100.0]
    pid_clamp = ChromiumMemoryPIDGovernor(target_mb=500.0)
    assert pid_clamp.evaluate_memory(1_000_000.0).intensity_pct == 100.0
    assert pid_clamp.evaluate_memory(-1_000_000.0).intensity_pct == 0.0


def test_gate_d_latency_and_memory_leak_guard() -> None:
    """Gate D: Enforces sub-200ms latency across 1,000 evaluations and bounded heap growth."""
    pid = ChromiumMemoryPIDGovernor(target_mb=512.0)
    pool = MultiTabSwarmPool(requested_tabs=16, queue_maxsize=2000)

    tracemalloc.start()
    snapshot_before = tracemalloc.take_snapshot()
    start_time = time.perf_counter()

    for i in range(1000):
        _ = pid.evaluate_memory(400.0 + (i % 200), dt=0.5)

    async def _bench() -> None:
        for i in range(200):
            await pool.enqueue(f"t_{i}", "https://bench.com", priority=i % 10)

        async def _dummy_worker(item: SwarmTaskItem) -> dict[str, str]:
            return {"id": item.task_id}

        _ = await pool.drain_with_worker(_dummy_worker, current_memory_mb=450.0)

    asyncio.run(_bench())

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
