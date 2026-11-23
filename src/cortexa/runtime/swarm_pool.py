"""Multi-Tab Swarm Orchestrator, Bounded Backpressure Queue, OS FD Guard & Memory PID Controller."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List


@dataclass(frozen=True)
class PIDMemoryDecision:
    current_mb: float
    target_mb: float
    error_mb: float
    intensity_pct: float
    action: str


class ChromiumMemoryPIDGovernor:
    """Closed-loop PID controller governing Chromium RSS memory and context rotation."""

    def __init__(
        self,
        target_mb: float = 512.0,
        kp: float = 0.65,
        ki: float = 0.08,
        kd: float = 0.15,
    ) -> None:
        self.target_mb = float(target_mb)
        self.kp = float(kp)
        self.ki = float(ki)
        self.kd = float(kd)
        self._integral = 0.0
        self._prev_error = 0.0

    def evaluate_memory(self, current_mb: float, dt: float = 1.0) -> PIDMemoryDecision:
        dt_safe = max(1e-3, float(dt))
        error = round(float(current_mb) - self.target_mb, 4)
        self._integral = max(-200.0, min(200.0, self._integral + error * dt_safe))
        derivative = (error - self._prev_error) / dt_safe
        self._prev_error = error

        raw = (self.kp * error) + (self.ki * self._integral) + (self.kd * derivative)
        intensity = round(max(0.0, min(100.0, raw)), 2)

        if error <= 0.0:
            action = "MAINTAIN_POOL"
        elif intensity >= 60.0:
            action = "HARD_ROTATE_CONTEXT"
        else:
            action = "TRIM_IDLE_PAGES"

        return PIDMemoryDecision(
            current_mb=float(current_mb),
            target_mb=self.target_mb,
            error_mb=error,
            intensity_pct=intensity,
            action=action,
        )


@dataclass(order=True)
class SwarmTaskItem:
    sort_index: int
    task_id: str = field(compare=False)
    url: str = field(compare=False)
    payload: Dict[str, Any] = field(default_factory=dict, compare=False)
    timeout_sec: float = field(default=12.0, compare=False)


class MultiTabSwarmPool:
    """Bounded backpressure multi-tab swarm pool with POSIX ulimit clamping and PID memory governance."""

    def __init__(
        self,
        requested_tabs: int = 8,
        queue_maxsize: int = 100,
        target_memory_mb: float = 512.0,
        simulated_nofile_soft: int | None = None,
        default_timeout_sec: float = 12.0,
    ) -> None:
        self.max_tabs = self.clamp_concurrency_by_ulimit(
            requested_tabs, simulated_nofile_soft
        )
        self.queue: asyncio.PriorityQueue[SwarmTaskItem] = asyncio.PriorityQueue(
            maxsize=queue_maxsize
        )
        self.pid_governor = ChromiumMemoryPIDGovernor(target_mb=target_memory_mb)
        self.context_rotations = 0
        self.default_timeout_sec = float(default_timeout_sec)

    @staticmethod
    def clamp_concurrency_by_ulimit(
        requested: int, simulated_soft: int | None = None
    ) -> int:
        soft = simulated_soft
        if soft is None:
            try:
                import resource

                soft, _ = resource.getrlimit(resource.RLIMIT_NOFILE)
            except Exception:
                soft = 4096
        safe_max = max(1, (int(soft) - 256) // 64)
        return max(1, min(int(requested), safe_max))

    async def enqueue(
        self,
        task_id: str,
        url: str,
        priority: int = 10,
        payload: Dict[str, Any] | None = None,
        timeout_sec: float | None = None,
    ) -> None:
        t_sec = self.default_timeout_sec if timeout_sec is None else float(timeout_sec)
        item = SwarmTaskItem(
            sort_index=-int(priority),
            task_id=task_id,
            url=url,
            payload=payload or {},
            timeout_sec=t_sec,
        )
        await self.queue.put(item)

    async def drain_with_worker(
        self,
        worker_fn: Callable[[SwarmTaskItem], Awaitable[Dict[str, Any]]],
        current_memory_mb: float = 400.0,
    ) -> List[Dict[str, Any]]:
        decision = self.pid_governor.evaluate_memory(current_memory_mb)
        if decision.action == "HARD_ROTATE_CONTEXT":
            self.context_rotations += 1

        sem = asyncio.Semaphore(self.max_tabs)
        results: List[Dict[str, Any]] = []

        async def _run_one(item: SwarmTaskItem) -> None:
            async with sem:
                if item.timeout_sec > 0:
                    try:
                        res = await asyncio.wait_for(
                            worker_fn(item), timeout=item.timeout_sec
                        )
                    except asyncio.TimeoutError:
                        res = {
                            "task_id": item.task_id,
                            "url": item.url,
                            "status": "TIMEOUT",
                            "error": f"Tarpit timeout exceeded ({item.timeout_sec}s)",
                            "timeout": True,
                        }
                else:
                    res = await worker_fn(item)
                results.append(res)

        items: List[SwarmTaskItem] = []
        while not self.queue.empty():
            items.append(await self.queue.get())
            self.queue.task_done()
        await asyncio.gather(*(_run_one(it) for it in items))
        return results

