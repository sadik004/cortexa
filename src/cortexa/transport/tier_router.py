"""4-Tier Smart Acquisition Cascade Router with Hierarchical Concurrency Bulkheads, AWS Full-Jitter Backoff & Circuit Breaker."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import inspect
import logging
import random
import threading
import time
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse

_logger = logging.getLogger(__name__)


class BulkheadTimeoutError(TimeoutError):
    """Raised when TieredConcurrencyBulkhead rejects a slot acquisition due to saturation."""


class TieredConcurrencyBulkhead:
    """Hierarchical concurrency bulkhead separating lightweight network tiers from heavy browser tiers."""

    _BROWSER_TIER_TOKENS = ("BROWSER", "TIER_3", "TIER_4", "HEADFUL")

    def __init__(
        self,
        max_network_concurrency: int = 128,
        max_browser_concurrency: int = 8,
    ) -> None:
        if int(max_network_concurrency) <= 0:
            raise ValueError(f"max_network_concurrency must be > 0, got {max_network_concurrency}")
        if int(max_browser_concurrency) <= 0:
            raise ValueError(f"max_browser_concurrency must be > 0, got {max_browser_concurrency}")

        self.max_network_concurrency = int(max_network_concurrency)
        self.max_browser_concurrency = int(max_browser_concurrency)
        self._metrics_lock = threading.Lock()
        self._loop_sems: Dict[int, Tuple[asyncio.Semaphore, asyncio.Semaphore]] = {}
        self.active_network = 0
        self.active_browser = 0
        self.peak_network = 0
        self.peak_browser = 0
        self.rejected_timeouts = 0

    def _get_semaphores(self) -> Tuple[asyncio.Semaphore, asyncio.Semaphore]:
        loop = asyncio.get_running_loop()
        loop_id = id(loop)
        with self._metrics_lock:
            pair = self._loop_sems.get(loop_id)
            if pair is None:
                pair = (
                    asyncio.Semaphore(self.max_network_concurrency),
                    asyncio.Semaphore(self.max_browser_concurrency),
                )
                self._loop_sems[loop_id] = pair
            return pair

    @classmethod
    def _is_browser_tier(cls, tier: Any) -> bool:
        val = getattr(tier, "value", tier)
        if isinstance(val, int):
            return val >= 3
        name_upper = str(getattr(tier, "name", val)).upper()
        return any(tok in name_upper for tok in cls._BROWSER_TIER_TOKENS)

    @asynccontextmanager
    async def slot(self, tier: Any, timeout: float = 30.0) -> AsyncIterator[None]:
        """Acquires a tier-bounded semaphore slot with backpressure timeout and cancellation-safe release."""
        net_sem, browser_sem = self._get_semaphores()
        is_browser = self._is_browser_tier(tier)
        sem = browser_sem if is_browser else net_sem

        acquired = False
        counted = False

        async def _acquire() -> None:
            nonlocal acquired
            await sem.acquire()
            acquired = True

        try:
            try:
                await asyncio.wait_for(_acquire(), timeout=float(timeout))
            except asyncio.TimeoutError as exc:
                with self._metrics_lock:
                    self.rejected_timeouts += 1
                raise BulkheadTimeoutError(
                    f"Bulkhead concurrency cap reached for {'browser' if is_browser else 'network'} tier={tier}"
                ) from exc

            with self._metrics_lock:
                if is_browser:
                    self.active_browser += 1
                    if self.active_browser > self.peak_browser:
                        self.peak_browser = self.active_browser
                else:
                    self.active_network += 1
                    if self.active_network > self.peak_network:
                        self.peak_network = self.active_network
                counted = True
            yield
        finally:
            try:
                if counted:
                    with self._metrics_lock:
                        if is_browser:
                            self.active_browser = max(0, self.active_browser - 1)
                        else:
                            self.active_network = max(0, self.active_network - 1)
            finally:
                if acquired:
                    sem.release()

    def get_metrics(self) -> Dict[str, int]:
        with self._metrics_lock:
            return {
                "active_network": self.active_network,
                "active_browser": self.active_browser,
                "peak_network": self.peak_network,
                "peak_browser": self.peak_browser,
                "rejected_timeouts": self.rejected_timeouts,
                "max_network_concurrency": self.max_network_concurrency,
                "max_browser_concurrency": self.max_browser_concurrency,
            }


class TokenBucketRateLimiter:
    """Async per-domain token-bucket rate limiter with strict cross-domain lock isolation."""

    def __init__(
        self,
        default_rpm: float = 120.0,
        default_burst: Optional[int] = None,
    ) -> None:
        if float(default_rpm) <= 0.0:
            raise ValueError(f"default_rpm must be > 0, got {default_rpm}")
        if default_burst is not None and int(default_burst) < 1:
            raise ValueError(f"default_burst must be >= 1, got {default_burst}")
        self.default_rpm = float(default_rpm)
        self.default_burst = int(default_burst) if default_burst is not None else None
        self._guard = threading.Lock()
        self._domain_locks: Dict[Tuple[int, str], asyncio.Lock] = {}
        # domain -> (available_tokens, last_refill_monotonic)
        self._buckets: Dict[str, Tuple[float, float]] = {}

    @staticmethod
    def _extract_domain(domain_or_url: str) -> str:
        raw = (domain_or_url or "").strip()
        if not raw:
            return "localhost"
        if "://" not in raw:
            raw = f"http://{raw}"
        return (urlparse(raw).hostname or "localhost").lower()

    def _get_domain_lock(self, domain: str) -> asyncio.Lock:
        loop_id = id(asyncio.get_running_loop())
        key = (loop_id, domain)
        with self._guard:
            lock = self._domain_locks.get(key)
            if lock is None:
                lock = asyncio.Lock()
                self._domain_locks[key] = lock
            return lock

    async def acquire(
        self,
        domain_or_url: str,
        rpm: Optional[float] = None,
        burst: Optional[int] = None,
    ) -> float:
        """Acquires 1 token for the target domain; awaits computed deficit delay without blocking other domains."""
        eff_rpm = self.default_rpm if rpm is None else float(rpm)
        if eff_rpm <= 0.0:
            raise ValueError(f"rpm must be > 0, got {eff_rpm}")
        rate = eff_rpm / 60.0
        eff_burst = (
            int(burst)
            if burst is not None
            else (self.default_burst if self.default_burst is not None else max(1, int(rate)))
        )
        capacity = float(max(1, eff_burst))
        domain = self._extract_domain(domain_or_url)
        dom_lock = self._get_domain_lock(domain)

        wait_s = 0.0
        async with dom_lock:
            now = time.monotonic()
            state = self._buckets.get(domain)
            if state is None:
                tokens, last_ts = capacity, now
            else:
                tokens, last_ts = state
                if now > last_ts:
                    tokens = min(capacity, tokens + (now - last_ts) * rate)
                    last_ts = now

            if tokens >= 1.0:
                tokens -= 1.0
                self._buckets[domain] = (tokens, last_ts)
                wait_s = 0.0
            else:
                deficit = 1.0 - tokens
                base_wait = deficit / rate
                future_ts = last_ts + base_wait
                wait_s = max(0.0, future_ts - now)
                self._buckets[domain] = (0.0, future_ts)

        if wait_s > 0.0:
            await asyncio.sleep(wait_s)
        return wait_s


class FourTierAcquisitionRouter:
    """Routes requests across Tier 0..4 with bulkhead isolation, automatic escalation, domain memory, and circuit breaking."""

    TIER_ORDER: Tuple[str, ...] = (
        "TIER_0_API",
        "TIER_1_HTTP",
        "TIER_2_JA4",
        "TIER_3_BROWSER",
        "TIER_4_HEADFUL",
    )

    def __init__(
        self,
        failure_threshold: int = 4,
        recovery_timeout_sec: float = 30.0,
        base_delay_sec: float = 0.05,
        max_delay_sec: float = 2.0,
        seed: Optional[int] = 42,
        bulkhead: Optional[TieredConcurrencyBulkhead] = None,
        max_network_concurrency: int = 128,
        max_browser_concurrency: int = 8,
        bulkhead_timeout_sec: float = 30.0,
        rate_limiter: Optional[TokenBucketRateLimiter] = None,
    ) -> None:
        self.failure_threshold = max(1, int(failure_threshold))
        self.recovery_timeout_sec = float(recovery_timeout_sec)
        self.base_delay_sec = float(base_delay_sec)
        self.max_delay_sec = float(max_delay_sec)
        self.bulkhead_timeout_sec = float(bulkhead_timeout_sec)
        self._rng = random.Random(seed)
        self._lock = threading.Lock()
        self.bulkhead = bulkhead or TieredConcurrencyBulkhead(
            max_network_concurrency=max_network_concurrency,
            max_browser_concurrency=max_browser_concurrency,
        )
        self.rate_limiter = rate_limiter
        self.domain_winning_tier: Dict[str, str] = {}
        self._domain_failures: Dict[str, int] = {}
        self._domain_opened_at: Dict[str, float] = {}

    @staticmethod
    def _domain(url: str) -> str:
        raw = (url or "").strip()
        if raw and "://" not in raw:
            raw = f"http://{raw}"
        return (urlparse(raw).hostname or "localhost").lower()

    def compute_full_jitter_delay(self, attempt: int) -> float:
        exp_pow = min(30, max(0, int(attempt) - 1))
        cap = min(self.max_delay_sec, self.base_delay_sec * (2 ** exp_pow))
        return round(self._rng.uniform(0.0, cap), 5)

    def get_circuit_state(self, url: str, now: Optional[float] = None) -> str:
        cur = time.monotonic() if now is None else float(now)
        dom = self._domain(url)
        with self._lock:
            fails = self._domain_failures.get(dom, 0)
            if fails < self.failure_threshold:
                return "CLOSED"
            opened_at = self._domain_opened_at.get(dom, cur)
            if (cur - opened_at) >= self.recovery_timeout_sec:
                return "HALF_OPEN"
            return "OPEN"

    def _record_success(self, dom: str, tier: str) -> None:
        with self._lock:
            self.domain_winning_tier[dom] = tier
            self._domain_failures[dom] = 0
            self._domain_opened_at.pop(dom, None)

    def _record_failure(self, dom: str, cur: float) -> None:
        with self._lock:
            fails = self._domain_failures.get(dom, 0) + 1
            self._domain_failures[dom] = fails
            if fails >= self.failure_threshold:
                self._domain_opened_at[dom] = cur

    def execute_cascade(
        self,
        url: str,
        tier_handlers: Dict[str, Callable[[str], Dict[str, Any]]],
        preferred_tier: Optional[str] = None,
        now: Optional[float] = None,
    ) -> Dict[str, Any]:
        cur = time.monotonic() if now is None else float(now)
        state = self.get_circuit_state(url, now=cur)
        if state == "OPEN":
            raise RuntimeError(f"CircuitBreaker is OPEN for {self._domain(url)}")

        dom = self._domain(url)
        with self._lock:
            start_tier = preferred_tier or self.domain_winning_tier.get(dom, "TIER_1_HTTP")
        start_idx = self.TIER_ORDER.index(start_tier) if start_tier in self.TIER_ORDER else 1

        attempted: List[str] = []
        for idx, tier in enumerate(self.TIER_ORDER[start_idx:], start=1):
            handler = tier_handlers.get(tier)
            if handler is None:
                continue
            attempted.append(tier)
            try:
                resp = handler(url)
                status = int(resp.get("status", 500))
                if 200 <= status < 400 and resp.get("body"):
                    self._record_success(dom, tier)
                    return {
                        **resp,
                        "winning_tier": tier,
                        "attempted_tiers": attempted,
                        "backoff_delay_s": self.compute_full_jitter_delay(idx),
                    }
            except Exception as exc:
                _logger.warning("Transport tier %s failed for %s: %s", tier, url, exc)
                continue

        self._record_failure(dom, cur)
        raise RuntimeError(f"All acquisition tiers failed for {url}: {attempted}")

    async def execute_cascade_async(
        self,
        url: str,
        tier_handlers: Dict[str, Callable[[str], Any]],
        preferred_tier: Optional[str] = None,
        now: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Async cascade execution enforcing TieredConcurrencyBulkhead per tier attempt."""
        cur = time.monotonic() if now is None else float(now)
        if self.get_circuit_state(url, now=cur) == "OPEN":
            raise RuntimeError(f"CircuitBreaker is OPEN for {self._domain(url)}")

        dom = self._domain(url)
        if self.rate_limiter is not None:
            await self.rate_limiter.acquire(dom)
        with self._lock:
            start_tier = preferred_tier or self.domain_winning_tier.get(dom, "TIER_1_HTTP")
        start_idx = self.TIER_ORDER.index(start_tier) if start_tier in self.TIER_ORDER else 1

        attempted: List[str] = []
        for idx, tier in enumerate(self.TIER_ORDER[start_idx:], start=1):
            handler = tier_handlers.get(tier)
            if handler is None:
                continue
            attempted.append(tier)
            try:
                async with self.bulkhead.slot(tier, timeout=self.bulkhead_timeout_sec):
                    out = handler(url)
                    resp = await out if inspect.isawaitable(out) else out
                status = int(resp.get("status", 500))
                if 200 <= status < 400 and resp.get("body"):
                    self._record_success(dom, tier)
                    return {
                        **resp,
                        "winning_tier": tier,
                        "attempted_tiers": attempted,
                        "backoff_delay_s": self.compute_full_jitter_delay(idx),
                    }
            except BulkheadTimeoutError:
                raise
            except Exception as exc:
                _logger.warning("Async transport tier %s failed for %s: %s", tier, url, exc)
                continue

        self._record_failure(dom, cur)
        raise RuntimeError(f"All acquisition tiers failed for {url}: {attempted}")

    @classmethod
    def create_headful_escalation_handler(
        cls,
        browser_provider: Any = None,
        settle_scroll: bool = True,
    ) -> Callable[[str], Any]:
        """Creates an async escalation handler executing a headful browser fetch with optional light human-scroll settle."""
        async def _headful_handler(target_url: str) -> Dict[str, Any]:
            if browser_provider is not None:
                return await browser_provider.fetch_page(target_url)
            from cortexa.providers.live_providers import PlaywrightBrowserPoolProvider
            prov = PlaywrightBrowserPoolProvider(headless=False, settle_scroll=settle_scroll)
            try:
                return await prov.fetch_page(target_url)
            finally:
                await prov.close()

        return _headful_handler
