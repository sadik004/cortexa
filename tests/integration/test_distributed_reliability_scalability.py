"""End-to-End Distributed Reliability, Scalability & MCP Integration Verification Suite.

Zero mocks (`unittest.mock` forbidden) and zero silent exception swallowing.
Exercises:
1. SQLite WAL & Stateful Redis (`ZPOPMIN` Lua + `ZREM` fallback) 16-thread contention,
   priority ordering, `heartbeat_task()`, and zombie `reclaim_expired_leases()`.
2. PostgreSQL `FOR UPDATE SKIP LOCKED` lease lifecycle and facade `get_task_queue()`.
3. Thread-safe non-stationary `BanditProxyRotator` (`decay_gamma`, `RLock`, 16-thread stress,
   `export_state`/`import_state`, UCB1 `+inf` cold-start, `min(30, ...)` backoff guard).
4. Cross-worker `BrowserClearanceBridge` sharing over a live `socketserver.TCPServer`,
   bare-domain `extract_domain`, expired shared-store eviction, and `proxy_rotator` feedback.
5. `TieredConcurrencyBulkhead` caps, network non-starvation, `TimeoutError` backpressure,
   cancellation-safe `sem.release()`, and `FourTierAcquisitionRouter.execute_cascade_async`.
6. Expanded `CortexaMCPServer` `tools/list` (>= 25 tools) and live `tools/call` dispatch.
"""
from __future__ import annotations

import asyncio
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import random
import socketserver
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import urllib.error
import urllib.request

import pytest

from cortexa.contracts.clearance import ClearanceLease
from cortexa.cortexa_facade import Cortexa
from cortexa.gateways.mcp_server import CortexaMCPServer
from cortexa.infra.task_queue import (
    BaseTaskQueue,
    PostgresTaskQueue,
    RedisTaskQueue,
    SQLiteTaskQueue,
    create_task_queue,
)
from cortexa.transport.bandit_proxy_rotator import BanditProxyRotator
from cortexa.transport.clearance_bridge import BrowserClearanceBridge
from cortexa.transport.tier_router import FourTierAcquisitionRouter, TieredConcurrencyBulkhead


class _StatefulRedisPipeline:
    def __init__(self, engine: "_StatefulRedisEngine") -> None:
        self._engine = engine
        self._ops: List[Tuple[Any, ...]] = []

    def hset(
        self,
        key: str,
        field: Optional[str] = None,
        value: Optional[str] = None,
        mapping: Optional[Dict[str, str]] = None,
    ) -> "_StatefulRedisPipeline":
        self._ops.append(("hset", key, field, value, mapping))
        return self

    def zadd(self, key: str, mapping: Dict[str, float]) -> "_StatefulRedisPipeline":
        self._ops.append(("zadd", key, mapping))
        return self

    def execute(self) -> List[Any]:
        results: List[Any] = []
        with self._engine._lock:
            for op in self._ops:
                if op[0] == "hset":
                    results.append(self._engine.hset(op[1], op[2], op[3], mapping=op[4]))
                elif op[0] == "zadd":
                    results.append(self._engine.zadd(op[1], op[2]))
            self._ops.clear()
        return results


class _StatefulRedisEngine:
    """Thread-safe in-memory Redis engine supporting Lua ZPOPMIN and optimistic ZREM fallback."""

    def __init__(self, enable_eval: bool = True) -> None:
        self._lock = threading.RLock()
        self._hashes: Dict[str, Dict[str, str]] = {}
        self._zsets: Dict[str, Dict[str, float]] = {}
        self.enable_eval = enable_eval

    def ping(self) -> bool:
        return True

    def pipeline(self) -> _StatefulRedisPipeline:
        return _StatefulRedisPipeline(self)

    def hset(
        self,
        key: str,
        field: Optional[str] = None,
        value: Optional[str] = None,
        mapping: Optional[Dict[str, str]] = None,
    ) -> int:
        with self._lock:
            bucket = self._hashes.setdefault(key, {})
            if field is not None and value is not None:
                bucket[str(field)] = str(value)
            if mapping:
                for k, v in mapping.items():
                    bucket[str(k)] = str(v)
            return 1

    def hgetall(self, key: str) -> Dict[str, str]:
        with self._lock:
            return dict(self._hashes.get(key, {}))

    def zadd(self, key: str, mapping: Dict[str, float]) -> int:
        with self._lock:
            z = self._zsets.setdefault(key, {})
            for m, s in mapping.items():
                z[str(m)] = float(s)
            return len(mapping)

    def zrange(self, key: str, start: int, end: int) -> List[str]:
        with self._lock:
            z = self._zsets.get(key, {})
            ordered = [k for k, _ in sorted(z.items(), key=lambda kv: (kv[1], kv[0]))]
            return ordered[start:] if end == -1 else ordered[start : end + 1]

    def zrem(self, key: str, member: str) -> int:
        with self._lock:
            z = self._zsets.get(key, {})
            if str(member) in z:
                del z[str(member)]
                return 1
            return 0

    def zcard(self, key: str) -> int:
        with self._lock:
            return len(self._zsets.get(key, {}))

    def scan_iter(self, match: str = "*") -> List[str]:
        with self._lock:
            prefix = match.rstrip("*")
            return [k for k in list(self._hashes.keys()) if k.startswith(prefix)]

    def eval(self, script: str, numkeys: int, *args: Any) -> Optional[List[str]]:
        _ = (script, numkeys)
        if not self.enable_eval:
            raise RuntimeError("ERR unknown command 'EVAL'")
        with self._lock:
            zset_key, prefix, now_str, leased_until = str(args[0]), str(args[1]), str(args[2]), str(args[3])
            z = self._zsets.get(zset_key, {})
            if not z:
                return None
            member, _score = min(z.items(), key=lambda kv: (kv[1], kv[0]))
            del z[member]
            h = self._hashes.setdefault(prefix + member, {})
            curr = h.get("status", "pending")
            prev = curr.split("retry:", 1)[1] if curr.startswith("retry:") else ""
            new_status = f"running:{prev}" if prev else "running"
            h["status"] = new_status
            h["started_at"] = now_str
            h["leased_until"] = leased_until
            return [member, h.get("url", ""), h.get("operation", ""), new_status]


class _TransactionalPgPool:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.queries: List[str] = []
        self.rows: Dict[int, Dict[str, Any]] = {}
        self._next_id = 1

    def getconn(self) -> "_PgConn":
        return _PgConn(self)

    def putconn(self, conn: "_PgConn") -> None:
        _ = conn

    def closeall(self) -> None:
        self.rows.clear()


class _PgCursor:
    def __init__(self, pool: _TransactionalPgPool) -> None:
        self._pool = pool
        self._rows: List[Tuple[Any, ...]] = []

    def __enter__(self) -> "_PgCursor":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        _ = (exc_type, exc, tb)

    def execute(self, sql: str, params: Optional[Tuple[Any, ...]] = None) -> None:
        norm = " ".join(sql.strip().split())
        with self._pool._lock:
            self._pool.queries.append(norm)
            low = norm.lower()
            if low.startswith("insert into tasks"):
                assert params is not None
                tid = self._pool._next_id
                self._pool._next_id += 1
                self._pool.rows[tid] = {
                    "id": tid,
                    "url": params[0],
                    "operation": params[1],
                    "priority": int(params[2]),
                    "status": "pending",
                    "leased_until": 0.0,
                }
                self._rows = [(tid,)]
            elif "for update skip locked" in low:
                cands = [
                    r for r in self._pool.rows.values()
                    if r["status"] == "pending" or str(r["status"]).startswith("retry:")
                ]
                cands.sort(key=lambda r: (-r["priority"], r["id"]))
                self._rows = [(cands[0]["id"], cands[0]["url"], cands[0]["operation"], cands[0]["status"])] if cands else []
            elif low.startswith("select id, status from tasks where") and "leased_until" in low:
                assert params is not None
                now_val = float(params[0])
                self._rows = [
                    (r["id"], r["status"])
                    for r in self._pool.rows.values()
                    if (r["status"] == "running" or str(r["status"]).startswith("running:"))
                    and 0.0 < float(r["leased_until"]) < now_val
                ]
            elif low.startswith("select status from tasks where id"):
                assert params is not None
                r = self._pool.rows.get(int(params[0]))
                self._rows = [(r["status"],)] if r else []
            elif low.startswith("select count(*) from tasks"):
                self._rows = [(sum(1 for r in self._pool.rows.values() if r["status"] == "pending" or str(r["status"]).startswith("retry:")),)]
            elif low.startswith("update tasks set status='completed'"):
                assert params is not None
                self._pool.rows[int(params[-1])]["status"] = "completed"
                self._pool.rows[int(params[-1])]["leased_until"] = 0.0
            elif low.startswith("update tasks set status='failed:lease_expired'"):
                assert params is not None
                self._pool.rows[int(params[-1])]["status"] = "failed:lease_expired"
                self._pool.rows[int(params[-1])]["leased_until"] = 0.0
            elif low.startswith("update tasks set leased_until="):
                assert params is not None
                self._pool.rows[int(params[1])]["leased_until"] = float(params[0])
            elif low.startswith("update tasks set status="):
                assert params is not None
                if "leased_until=0.0" in low:
                    self._pool.rows[int(params[1])]["status"] = str(params[0])
                    self._pool.rows[int(params[1])]["leased_until"] = 0.0
                else:
                    self._pool.rows[int(params[2])]["status"] = str(params[0])
                    self._pool.rows[int(params[2])]["leased_until"] = float(params[1])

    def fetchone(self) -> Optional[Tuple[Any, ...]]:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> List[Tuple[Any, ...]]:
        return list(self._rows)


class _PgConn:
    def __init__(self, pool: _TransactionalPgPool) -> None:
        self._pool = pool

    def cursor(self) -> _PgCursor:
        return _PgCursor(self._pool)

    def commit(self) -> None:
        return None


def test_sqlite_wal_16_thread_contention_and_zombie_lease_reaper(tmp_path: Path) -> None:
    db_file = tmp_path / "integ_tasks.db"
    q = create_task_queue(f"sqlite:///{db_file}", lease_timeout_sec=0.12)
    assert isinstance(q, SQLiteTaskQueue) and isinstance(q, BaseTaskQueue)

    t_alive = q.push_task("https://target.io/alive", "scrape", priority=10)
    t_zombie = q.push_task("https://target.io/zombie", "scrape", priority=5)
    p1 = q.pop_task()
    p2 = q.pop_task()
    assert p1 is not None and p1["id"] == t_alive
    assert p2 is not None and p2["id"] == t_zombie

    time.sleep(0.06)
    assert q.heartbeat_task(t_alive, extend_sec=5.0) is True
    time.sleep(0.09)
    assert q.reclaim_expired_leases(max_retries=2) == 1
    assert q.get_task_status(t_zombie) == "retry:1"

    repop = q.pop_task()
    assert repop is not None and repop["id"] == t_zombie
    time.sleep(0.14)
    assert q.reclaim_expired_leases(max_retries=2) == 1
    assert q.get_task_status(t_zombie) == "failed:lease_expired"
    assert q.pop_task() is None

    q.complete_task(t_alive)
    assert q.get_task_status(t_alive) == "completed"
    assert q.heartbeat_task(t_alive) is False

    # 16-thread contention test (64 unique tasks, zero duplicate deliveries)
    expected = {q.push_task(f"https://target.io/item/{i}", "scrape", priority=i % 7) for i in range(64)}
    claimed: List[int] = []
    lock = threading.Lock()
    barrier = threading.Barrier(16)

    def _worker() -> None:
        barrier.wait()
        while True:
            job = q.pop_task()
            if job is None:
                break
            with lock:
                claimed.append(int(job["id"]))
            q.complete_task(job["id"])

    threads = [threading.Thread(target=_worker) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15.0)

    assert len(claimed) == 64 and set(claimed) == expected
    assert q.count_pending() == 0

    facade_q = Cortexa().get_task_queue(f"sqlite:///{tmp_path / 'facade_tasks.db'}")
    assert isinstance(facade_q, SQLiteTaskQueue)


@pytest.mark.parametrize("enable_eval", [True, False])
def test_redis_lua_and_zrem_fallback_leases_and_16_thread_contention(enable_eval: bool) -> None:
    eng = _StatefulRedisEngine(enable_eval=enable_eval)
    rq = RedisTaskQueue(client=eng, namespace="integ", lease_timeout_sec=0.10)
    rq.init_queue()

    low_id = rq.push_task("https://r.io/low", "crawl", priority=1)
    high_id = rq.push_task("https://r.io/high", "crawl", priority=10)
    assert rq.count_pending() == 2

    top = rq.pop_task()
    nxt = rq.pop_task()
    assert top is not None and top["id"] == high_id
    assert nxt is not None and nxt["id"] == low_id
    assert rq.heartbeat_task(high_id, extend_sec=5.0) is True

    time.sleep(0.13)
    assert rq.reclaim_expired_leases(max_retries=2) == 1
    assert rq.get_task_status(low_id) == "retry:1"
    rq.complete_task(high_id)

    ids = {str(rq.push_task(f"https://r.io/b/{i}", "scrape", priority=i)) for i in range(40)}
    claimed: List[str] = []
    lock = threading.Lock()
    bar = threading.Barrier(16)

    def _worker() -> None:
        bar.wait()
        while True:
            job = rq.pop_task()
            if job is None:
                break
            with lock:
                claimed.append(str(job["id"]))
            rq.complete_task(job["id"])

    threads = [threading.Thread(target=_worker) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10.0)
    assert len(claimed) >= 40 and ids.issubset(set(claimed))


def test_postgres_skip_locked_lease_reaper() -> None:
    pool = _TransactionalPgPool()
    pq = PostgresTaskQueue(conn_pool=pool, lease_timeout_sec=0.10)
    pq.init_queue()
    p1 = pq.push_task("https://pg.io/1", "scrape", priority=1)
    p2 = pq.push_task("https://pg.io/2", "scrape", priority=99)
    assert pq.count_pending() == 2
    job = pq.pop_task()
    assert job is not None and job["id"] == p2
    assert any("FOR UPDATE SKIP LOCKED" in sql.upper() for sql in pool.queries)
    assert pq.heartbeat_task(p2, extend_sec=5.0) is True
    pq.complete_task(p2)
    assert pq.get_task_status(p2) == "completed"

    z = pq.pop_task()
    assert z is not None and z["id"] == p1
    time.sleep(0.13)
    assert pq.reclaim_expired_leases(max_retries=2) == 1
    assert pq.get_task_status(p1) == "retry:1"
    pq.close()


def test_bandit_non_stationary_adaptation_and_16_thread_rlock() -> None:
    rot = BanditProxyRotator(proxies=["http://fast:8000", "http://deg:8000"], decay_gamma=0.95, seed=17)
    assert rot.compute_ucb1_score(rot._arms["http://fast:8000"]) == float("inf")

    now = 1_000.0
    for _ in range(200):
        now += 1.0
        rot.record_outcome("http://deg:8000", 200, 120.0, now=now)
    assert rot._arms["http://deg:8000"].alpha < 25.0

    for _ in range(15):
        now += 1.0
        rot.record_outcome("http://deg:8000", 403, 900.0, now=now)
    for _ in range(20):
        now += 1.0
        rot.record_outcome("http://fast:8000", 200, 80.0, now=now)

    after_cd = rot._arms["http://deg:8000"].cooldown_until + 5.0
    wins = sum(1 for _ in range(100) if rot.select_proxy("thompson", now=after_cd).proxy_url == "http://fast:8000")
    assert wins >= 85

    # Overflow guard
    rot._arms["http://deg:8000"].consecutive_failures = 2000
    rot.record_outcome("http://deg:8000", 429, 500.0, now=after_cd)

    state = rot.export_state()
    rot_b = BanditProxyRotator(proxies=["http://fast:8000", "http://deg:8000"], decay_gamma=0.95)
    w = 0.6
    rot_b.import_state(state, blend_weight=w)
    assert abs(rot_b._arms["http://fast:8000"].alpha - ((1.0 - w) * 1.0 + w * state["http://fast:8000"]["alpha"])) < 1e-6

    # 16-thread contention
    mt = BanditProxyRotator(proxies=["http://a:80", "http://b:80", "http://c:80"], decay_gamma=0.98)
    bar = threading.Barrier(16)

    def _run_bandit(tid: int) -> None:
        bar.wait()
        for i in range(120):
            arm = mt.select_proxy(policy="thompson" if i % 2 == 0 else "ucb1")
            mt.record_outcome(arm.proxy_url, 200 if (tid + i) % 4 else 503, 90.0 + i)

    threads = [threading.Thread(target=_run_bandit, args=(i,)) for i in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15.0)
    assert sum(a.pulls for a in mt._arms.values()) == 1920


def test_cross_worker_clearance_sharing_over_live_tcp_server() -> None:
    assert BrowserClearanceBridge.extract_domain("example.com") == "example.com"
    token = f"clear_{random.randint(10000, 99999)}"

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if token in self.headers.get("Cookie", ""):
                body = b"<html>OK_CLEARED</html>"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                body = b"<html>Just a moment... cf-turnstile</html>"
                self.send_response(403)
                self.send_header("cf-mitigated", "challenge")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            _ = (format, args)

    class _TCP(socketserver.ThreadingMixIn, socketserver.TCPServer):
        allow_reuse_address = True

    with _TCP(("127.0.0.1", 0), _Handler) as srv:
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            async def _fetch(url: str, headers: Dict[str, str], proxy: Optional[str] = None) -> Dict[str, Any]:
                _ = proxy
                req = urllib.request.Request(url, headers=headers)
                try:
                    with urllib.request.urlopen(req, timeout=5.0) as resp:
                        return {"status": resp.status, "headers": dict(resp.headers.items()), "body": resp.read().decode()}
                except urllib.error.HTTPError as e:
                    return {"status": e.code, "headers": dict(e.headers.items()), "body": e.read().decode(errors="ignore")}

            solves = 0

            async def _solver1(url: str) -> ClearanceLease:
                nonlocal solves
                solves += 1
                return ClearanceLease(
                    domain=BrowserClearanceBridge.extract_domain(url),
                    cookies={"cf_clearance": token},
                    headers={"User-Agent": "CortexaTest"},
                    proxy_url="http://p_shared:8080",
                    ttl_seconds=300.0,
                )

            async def _solver2_forbidden(url: str) -> ClearanceLease:
                raise AssertionError(f"Worker 2 unexpectedly invoked browser solver for {url}")

            shared: Dict[str, str] = {}
            rot = BanditProxyRotator(proxies=["http://p_shared:8080"])
            b1 = BrowserClearanceBridge(proxy_rotator=rot, shared_store=shared)
            b2 = BrowserClearanceBridge(proxy_rotator=rot, shared_store=shared)

            target = f"http://127.0.0.1:{port}/index"
            r1 = asyncio.run(b1.fetch_with_promotion(target, _fetch, _solver1))
            r2 = asyncio.run(b2.fetch_with_promotion(target, _fetch, _solver2_forbidden))
            assert r1["status"] == 200 and solves == 1
            assert r2["status"] == 200 and r2["clearance_reused"] is True and solves == 1
            assert rot._arms["http://p_shared:8080"].successes >= 1

            # Expired shared lease eviction
            expired_payload = json.dumps(
                {
                    "domain": "stale.example",
                    "cookies": {"a": "b"},
                    "headers": {},
                    "acquired_at": time.time() - 9999.0,
                    "ttl_seconds": 10.0,
                }
            )
            shared["cortexa:lease:stale.example"] = expired_payload
            assert b2.get_valid_lease("https://stale.example/x") is None
            assert "cortexa:lease:stale.example" not in shared
        finally:
            srv.shutdown()


def test_tiered_concurrency_bulkhead_and_async_cascade() -> None:
    async def _run() -> None:
        bh = TieredConcurrencyBulkhead(max_network_concurrency=16, max_browser_concurrency=3)

        async def _b() -> None:
            async with bh.slot("TIER_3_BROWSER", timeout=5.0):
                await asyncio.sleep(0.025)

        async def _n() -> None:
            async with bh.slot("TIER_1_HTTP", timeout=5.0):
                await asyncio.sleep(0.005)

        await asyncio.gather(*[_b() for _ in range(15)], *[_n() for _ in range(20)])
        m = bh.get_metrics()
        assert m["peak_browser"] == 3
        assert m["active_browser"] == 0 and m["active_network"] == 0

        # Timeout & cancellation cleanup
        tight = TieredConcurrencyBulkhead(max_network_concurrency=4, max_browser_concurrency=1)
        entered = asyncio.Event()

        async def _hold_then_cancel() -> None:
            async with tight.slot("TIER_3_BROWSER", timeout=2.0):
                entered.set()
                await asyncio.sleep(5.0)

        holder = asyncio.create_task(_hold_then_cancel())
        await entered.wait()
        with pytest.raises(TimeoutError):
            async with tight.slot("TIER_3_BROWSER", timeout=0.05):
                pass
        assert tight.get_metrics()["rejected_timeouts"] == 1
        holder.cancel()
        with pytest.raises(asyncio.CancelledError):
            await holder
        assert tight.get_metrics()["active_browser"] == 0

        router = FourTierAcquisitionRouter(max_network_concurrency=8, max_browser_concurrency=2)
        res = await router.execute_cascade_async(
            "https://cascade.example/page",
            tier_handlers={
                "TIER_1_HTTP": lambda _u: {"status": 403, "body": ""},
                "TIER_3_BROWSER": lambda _u: {"status": 200, "body": "ok_browser"},
            },
        )
        assert res["winning_tier"] == "TIER_3_BROWSER"
        assert router.bulkhead.get_metrics()["active_browser"] == 0

    asyncio.run(_run())


def test_expanded_mcp_server_list_and_live_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORTEXA_MCP_PROFILE", "full")
    srv = CortexaMCPServer()
    tools_resp = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    tools = tools_resp["result"]["tools"]
    names = {t["name"] for t in tools}
    assert len(tools) >= 25
    assert {"cortexa_scrape_html", "cortexa_build_client_preview", "audit_biometrics", "memory_pid_health", "rag_chunk"}.issubset(names)

    calls = [
        ("cortexa_scrape_html", {"url": "https://example.com", "html": "<h1>Title</h1><p>Real prose text.</p>"}),
        ("cortexa_build_client_preview", {"records": [{"a": 1}, {"a": 2}], "visible_rows": 1}),
        ("audit_biometrics", {"samples": [110.0, 125.0, 130.0, 140.0, 132.0]}),
        ("memory_pid_health", {"current_rss_mb": 640.0, "target_rss_mb": 512.0}),
        ("check_cannibalization", {"query_a": "q1", "query_b": "q2", "urls_a": ["https://a.com/1"], "urls_b": ["https://a.com/1"]}),
        ("audit_csr_drift", {"raw_html": "<h1>SSR</h1>", "rendered_html": "<h1>SSR</h1><p>Hydrated DOM</p>"}),
        ("run_graphql_security_audit", {"endpoint": "https://example.com/graphql"}),
        ("run_security_audit_on_page", {"target_url": "https://example.com", "html": "<script>x.innerHTML=1</script>"}),
        ("quant_pit_align", {"filing": {"filing_date": "2026-01-01", "value": "99.95"}, "as_of_date": "2026-02-01"}),
        ("get_provider_matrix", {}),
        ("rag_chunk", {"text": "# Section\nClean paragraph content here.", "max_tokens": 64}),
        ("stealth_click", {"x": 50.0, "y": 80.0}),
        ("stealth_type", {"text": "abc"}),
        ("execute_workflow", {"workflow_id": "wf-integ", "goal": "extract"}),
        ("inspect_state", {"workflow_id": "wf-integ"}),
    ]
    for i, (tool, args) in enumerate(calls, start=10):
        resp = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": tool, "arguments": args}})
        assert "error" not in resp
        assert resp["result"]["isError"] is False
        assert json.loads(resp["result"]["content"][0]["text"]) is not None
