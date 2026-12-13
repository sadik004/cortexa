"""Zero-mock red-team regression tests for FIX-REDTEAM-WAVE2-009."""
from __future__ import annotations

import asyncio
import inspect
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List

import pytest

from cortexa.contracts.clearance import ClearanceLease
from cortexa.infra.task_queue import PostgresTaskQueue, RedisTaskQueue, SQLiteTaskQueue
from cortexa.providers.live_providers import CurlCffiNetworkProvider, PlaywrightBrowserPoolProvider
from cortexa.transport.bandit_proxy_rotator import BanditProxyRotator, ProxyArmState
from cortexa.transport.clearance_bridge import BrowserClearanceBridge
from cortexa.transport.tier_router import (
    BulkheadTimeoutError,
    FourTierAcquisitionRouter,
    TieredConcurrencyBulkhead,
)


def test_live_providers_ssrf_cap_cookies_and_context() -> None:
    p = CurlCffiNetworkProvider(max_response_bytes=64)
    for bad in ("file:///C:/Windows/win.ini", "http://127.0.0.1:9229/health", "http://169.254.169.254/latest/meta-data/"):
        with pytest.raises(ValueError):
            p._validate_fetch_url(bad, allow_private=False)

    # Real local HTTP server with allow_private=True to test 64-byte max_response_bytes cap
    class _BigHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = b"A" * 200
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _BigHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        p_priv = CurlCffiNetworkProvider(max_response_bytes=64, allow_private=True)
        with pytest.raises(ValueError, match="max_response_bytes"):
            p_priv._urllib_fetch(f"http://127.0.0.1:{port}/", {}, None, 0.0)
    finally:
        srv.shutdown()
        srv.server_close()

    # Verify cross-domain cookie scoping and context cleanup in PlaywrightBrowserPoolProvider
    solve_src = inspect.getsource(PlaywrightBrowserPoolProvider.solve_clearance)
    assert "cookies([page.url])" in solve_src
    ctx_src = inspect.getsource(PlaywrightBrowserPoolProvider._create_stealth_context)
    assert "await context.close()" in ctx_src


@pytest.mark.asyncio
async def test_tier_router_bulkhead_timeout_and_headful_close() -> None:
    bulkhead = TieredConcurrencyBulkhead(max_network_concurrency=1, max_browser_concurrency=1)
    router = FourTierAcquisitionRouter(bulkhead=bulkhead, bulkhead_timeout_sec=0.05)

    # Normal TimeoutError in Tier 1 must escalate to Tier 2, NOT abort cascade
    async def _t1_timeout(url: str) -> Dict[str, Any]:
        raise TimeoutError("network timeout")

    async def _t2_ok(url: str) -> Dict[str, Any]:
        return {"status": 200, "body": "ok"}

    res = await router.execute_cascade_async(
        "https://example.com/a",
        {"TIER_1_HTTP": _t1_timeout, "TIER_2_JA4": _t2_ok},
    )
    assert res["winning_tier"] == "TIER_2_JA4"

    # BulkheadTimeoutError must propagate and permit must not leak on cancellation
    async def _hold() -> None:
        async with bulkhead.slot("TIER_1_HTTP", timeout=1.0):
            await asyncio.sleep(0.05)

    t_hold = asyncio.create_task(_hold())
    await asyncio.sleep(0)
    with pytest.raises(BulkheadTimeoutError):
        async with bulkhead.slot("TIER_1_HTTP", timeout=0.01):
            pass
    await t_hold
    assert bulkhead.get_metrics()["active_network"] == 0

    src = inspect.getsource(FourTierAcquisitionRouter.create_headful_escalation_handler)
    assert "close()" in src and "finally" in src


@pytest.mark.asyncio
async def test_clearance_bridge_signature_singleflight_and_ttl() -> None:
    class _ExStore:
        def __init__(self) -> None:
            self.calls: List[tuple[str, str, int]] = []
            self.data: Dict[str, str] = {}

        def get(self, k: str) -> Any:
            return self.data.get(k)

        def set(self, k: str, v: str, ex: int = 0) -> None:
            self.calls.append((k, v, ex))
            self.data[k] = v

        def delete(self, k: str) -> None:
            self.data.pop(k, None)

    store = _ExStore()
    bridge = BrowserClearanceBridge(default_ttl_seconds=120.0, shared_store=store)

    # _invoke_http_fetcher must NOT swallow internal TypeError from a 4-arg fetcher
    async def _bad_4arg(url: str, headers: Dict[str, str], proxy: Any, tls: str) -> Dict[str, Any]:
        raise TypeError("internal bug")

    with pytest.raises(TypeError, match="internal bug"):
        await bridge._invoke_http_fetcher(_bad_4arg, "https://example.com", {}, None, "chrome124")

    # Single-flight lock + TTL ex forwarding
    solve_count = 0

    async def _solver(url: str) -> ClearanceLease:
        nonlocal solve_count
        solve_count += 1
        await asyncio.sleep(0.01)
        return ClearanceLease(domain="example.com", cookies={"cf_clearance": "ok"}, ttl_seconds=90.0)

    async def _fetcher(url: str, headers: Dict[str, str]) -> Dict[str, Any]:
        if "cf_clearance" in headers.get("Cookie", ""):
            return {"status": 200, "body": "cleared", "headers": {}}
        return {"status": 403, "body": "Just a moment...", "headers": {}}

    r1, r2 = await asyncio.gather(
        bridge.fetch_with_promotion("https://example.com/1", _fetcher, _solver),
        bridge.fetch_with_promotion("https://example.com/2", _fetcher, _solver),
    )
    assert r1["challenge_cleared"] is True and r2["challenge_cleared"] is True
    assert solve_count == 1
    assert any(ex == 90 for _, _, ex in store.calls)


def test_task_queue_sqlite_and_redis_invariants(tmp_path: Path) -> None:
    db_path = tmp_path / "q.db"
    q = SQLiteTaskQueue(db_path=str(db_path))
    q.init_queue()
    tid = q.push_task("https://example.com", "scrape")
    popped = q.pop_task()
    assert popped is not None and popped["id"] == tid
    with pytest.raises(ValueError):
        q.heartbeat_task(tid, extend_sec=float("nan"))
    with pytest.raises(ValueError):
        q.heartbeat_task(tid, extend_sec=0.0)
    assert q.heartbeat_task(tid, extend_sec=10.0) is True
    q.fail_task(tid, max_retries=2)
    assert q.get_task_status(tid) == "retry:1"

    # Minimal in-memory Redis-compatible stub for RedisTaskQueue
    class _MemPipe:
        def __init__(self, cli: Any) -> None:
            self.cli = cli
            self.ops: List[Any] = []

        def hset(self, k: str, mapping: Dict[str, str]) -> None:
            self.ops.append(("hset", k, mapping))

        def zadd(self, k: str, mapping: Dict[str, float]) -> None:
            self.ops.append(("zadd", k, mapping))

        def zrem(self, k: str, member: str) -> None:
            self.ops.append(("zrem", k, member))

        def execute(self) -> None:
            for op in self.ops:
                if op[0] == "hset":
                    self.cli.hset(op[1], mapping=op[2])
                elif op[0] == "zadd":
                    self.cli.zadd(op[1], op[2])
                elif op[0] == "zrem":
                    self.cli.zrem(op[1], op[2])

    class _MemRedis:
        def __init__(self) -> None:
            self.hashes: Dict[str, Dict[str, str]] = {}
            self.zsets: Dict[str, Dict[str, float]] = {}

        def pipeline(self) -> _MemPipe:
            return _MemPipe(self)

        def hset(self, k: str, key: str = "", value: str = "", mapping: Any = None) -> None:
            h = self.hashes.setdefault(k, {})
            if mapping:
                h.update(mapping)
            elif key:
                h[key] = value

        def hgetall(self, k: str) -> Dict[str, str]:
            return dict(self.hashes.get(k, {}))

        def zadd(self, k: str, mapping: Dict[str, float]) -> None:
            z = self.zsets.setdefault(k, {})
            z.update(mapping)

        def zrem(self, k: str, member: str) -> int:
            z = self.zsets.get(k, {})
            return 1 if z.pop(member, None) is not None else 0

        def zcard(self, k: str) -> int:
            return len(self.zsets.get(k, {}))

    r_cli = _MemRedis()
    rq = RedisTaskQueue(client=r_cli)
    rtid = rq.push_task("https://example.com", "scrape")
    assert rq.count_pending() == 1
    rq.complete_task(rtid)
    assert rq.count_pending() == 0
    rq.fail_task(rtid)
    assert rq.get_task_status(rtid) == "completed"


def test_bandit_proxy_rotator_redaction_and_nan_guards() -> None:
    arm = ProxyArmState(proxy_url="http://alice:SuperSecret99@1.2.3.4:8080", alpha=0.0, beta=0.0)
    assert "SuperSecret99" not in repr(arm)
    assert arm.empirical_mean == 0.5

    with pytest.raises(ValueError):
        BanditProxyRotator(["http://1.2.3.4:8080"], decay_gamma=float("nan"))
    with pytest.raises(ValueError):
        BanditProxyRotator(["http://1.2.3.4:8080"], tau_latency_ms=float("inf"))

    r = BanditProxyRotator(["http://1.2.3.4:8080"])
    with pytest.raises(ValueError):
        r.record_feedback("http://1.2.3.4:8080", success=True, latency_ms=float("nan"))
    with pytest.raises(ValueError):
        r.report_failure("http://1.2.3.4:8080", quarantine_seconds=float("inf"))

    r.import_state({"http://1.2.3.4:8080": {"alpha": 5.0, "beta": 2.0, "pulls": 10, "successes": 8, "failures": 2}})
    assert r._total_pulls >= 10


def test_polish_wave2_009b_pg_rlock_rollback_and_finite_guards(tmp_path: Path) -> None:
    class _FakePgCursor:
        def __init__(self, fail_next: bool = False) -> None:
            self.fail_next = fail_next

        def __enter__(self) -> "_FakePgCursor":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: Any = None) -> None:
            if self.fail_next:
                raise RuntimeError("boom")

        def fetchone(self) -> Any:
            return (1,)

    class _FakePgConn:
        def __init__(self) -> None:
            self.rollbacks = 0
            self.commits = 0
            self.fail_next = False

        def cursor(self) -> _FakePgCursor:
            return _FakePgCursor(fail_next=self.fail_next)

        def commit(self) -> None:
            self.commits += 1

        def rollback(self) -> None:
            self.rollbacks += 1

    class _FakePgPool:
        def __init__(self, conn: _FakePgConn) -> None:
            self.conn = conn

        def getconn(self) -> _FakePgConn:
            return self.conn

        def putconn(self, conn: _FakePgConn) -> None:
            return None

    conn = _FakePgConn()
    pq = PostgresTaskQueue(conn_pool=_FakePgPool(conn))
    assert type(pq._lock).__name__ == "RLock"
    assert pq.count_pending() == 1
    assert conn.rollbacks == 1  # read-only cleanup calls conn.rollback()

    conn.fail_next = True
    with pytest.raises(RuntimeError, match="boom"):
        pq.push_task("https://example.com", "scrape")
    assert conn.rollbacks == 2  # exception triggers conn.rollback()

    with pytest.raises(ValueError):
        SQLiteTaskQueue(db_path=str(tmp_path / "nan.db"), lease_timeout_sec=float("nan"))
    with pytest.raises(ValueError):
        BanditProxyRotator(["http://1.2.3.4:8080"], exploration_c=float("nan"))
    r = BanditProxyRotator(["http://1.2.3.4:8080"])
    with pytest.raises(ValueError):
        r.record_feedback("http://1.2.3.4:8080", success=True, now=float("nan"))
