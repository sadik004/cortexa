"""Pluggable Distributed Storage & Task Queue Backend (SQLite WAL, Redis, PostgreSQL).

Provides:
1. BaseTaskQueue: Abstract contract with visibility leases, heartbeat, and zombie lease reaper.
2. SQLiteTaskQueue: Thread-safe SQLite WAL-mode priority queue with BEGIN IMMEDIATE transactions.
3. RedisTaskQueue: High-throughput Redis/Valkey ZSET + Hash queue with atomic Lua ZPOPMIN and optimistic ZREM fallback.
4. PostgresTaskQueue: Relational distributed queue using SELECT ... FOR UPDATE SKIP LOCKED.
5. create_task_queue: URI-based factory with environment variable precedence.
"""

from __future__ import annotations

import logging
import os
import random
import sqlite3
import threading
import time
import uuid
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Union

from cortexa.contracts.exceptions import ProviderUnavailableError

logger = logging.getLogger(__name__)

try:
    import redis

    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False

try:
    import psycopg2
    from psycopg2 import pool as psycopg2_pool

    POSTGRES_AVAILABLE = True
except ImportError:
    POSTGRES_AVAILABLE = False


TASK_QUEUE_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL,
    operation TEXT NOT NULL,
    priority INTEGER DEFAULT 0,
    status TEXT DEFAULT 'pending',
    leased_until REAL DEFAULT 0.0,
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_tasks_status_prio ON tasks (status, priority DESC, id ASC);
"""

POSTGRES_TASK_QUEUE_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id SERIAL PRIMARY KEY,
    url TEXT NOT NULL,
    operation TEXT NOT NULL,
    priority INTEGER DEFAULT 0,
    status TEXT DEFAULT 'pending',
    leased_until DOUBLE PRECISION DEFAULT 0.0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    completed_at TIMESTAMP WITH TIME ZONE
);
CREATE INDEX IF NOT EXISTS idx_tasks_status_priority ON tasks (status, priority DESC, id ASC);
"""


def _extract_retry_count(status: str) -> int:
    """Extracts the numeric retry count from status strings like 'retry:2' or 'running:2'."""
    for prefix in ("retry:", "running:"):
        if status.startswith(prefix):
            sub = status.split(prefix, 1)[1]
            if sub.isdigit():
                return int(sub)
    return 0


def _rollback_quietly(conn: Any, context: str) -> None:
    try:
        conn.execute("ROLLBACK;")
    except sqlite3.Error as rb_exc:
        logger.debug("Rollback skipped during %s: %s", context, rb_exc)


def _pg_rollback_quietly(conn: Any, context: str) -> None:
    try:
        if conn is not None and hasattr(conn, "rollback"):
            conn.rollback()
    except Exception as rb_exc:
        logger.debug("Postgres rollback skipped during %s: %s", context, rb_exc)


class BaseTaskQueue(ABC):
    """Abstract interface defining standard lifecycle and lease operations for all task queue backends."""

    def __init__(self, lease_timeout_sec: float = 60.0) -> None:
        import math

        lt = float(lease_timeout_sec)
        if not (math.isfinite(lt) and lt > 0.0):
            raise ValueError(f"lease_timeout_sec must be finite and > 0, got {lease_timeout_sec}")
        self.lease_timeout_sec = lt

    @abstractmethod
    def init_queue(self) -> None:
        """Initializes underlying schema or verifies backend readiness."""

    @abstractmethod
    def push_task(self, url: str, operation: str, priority: int = 0) -> Union[int, str]:
        """Enqueues a task and returns its unique identifier."""

    @abstractmethod
    def pop_task(self) -> Optional[Dict[str, Any]]:
        """Atomically leases the highest-priority pending/retryable task and marks it 'running'."""

    @abstractmethod
    def complete_task(self, task_id: Union[int, str]) -> None:
        """Marks a leased task as completed and clears its lease."""

    @abstractmethod
    def fail_task(self, task_id: Union[int, str], max_retries: int = 3) -> None:
        """Transitions a failed task to retry:N or terminal 'failed'."""

    @abstractmethod
    def heartbeat_task(
        self, task_id: Union[int, str], extend_sec: Optional[float] = None
    ) -> bool:
        """Extends lease expiration for a currently running task."""

    @abstractmethod
    def reclaim_expired_leases(self, max_retries: int = 3) -> int:
        """Reclaims expired running leases to retry:N or 'failed:lease_expired'."""

    @abstractmethod
    def get_task_status(self, task_id: Union[int, str]) -> Optional[str]:
        """Returns the current lifecycle status string for task_id, or None."""

    @abstractmethod
    def count_pending(self) -> int:
        """Returns the number of pending or retryable tasks."""

    def close(self) -> None:
        """Releases any backend connection resources."""


class SQLiteTaskQueue(BaseTaskQueue):
    """Thread-safe SQLite WAL-mode priority queue with BEGIN IMMEDIATE transactional leasing."""

    def __init__(
        self,
        db_path: str = "cortexa_tasks.db",
        timeout: float = 30.0,
        lease_timeout_sec: float = 60.0,
        auto_init: bool = True,
        **kwargs: Any,
    ) -> None:
        super().__init__(lease_timeout_sec=lease_timeout_sec)
        _ = kwargs
        if db_path.startswith("sqlite:///"):
            db_path = db_path[len("sqlite:///") :]
        self.db_path = db_path
        self.timeout = float(timeout)
        self._lock = threading.RLock()
        if auto_init:
            self.init_queue()

    def init_queue(self) -> None:
        with self._lock:
            conn = sqlite3.connect(self.db_path, timeout=self.timeout, check_same_thread=False)
            try:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA synchronous=NORMAL;")
                conn.executescript(TASK_QUEUE_SCHEMA)
                cols = [r[1] for r in conn.execute("PRAGMA table_info(tasks);").fetchall()]
                if "leased_until" not in cols:
                    conn.execute("ALTER TABLE tasks ADD COLUMN leased_until REAL DEFAULT 0.0;")
                conn.commit()
            finally:
                conn.close()

    def push_task(
        self, url: str, operation: str, priority: int = 0, max_attempts: int = 8
    ) -> int:
        for attempt in range(max_attempts):
            conn: Optional[sqlite3.Connection] = None
            try:
                with self._lock:
                    conn = sqlite3.connect(self.db_path, timeout=self.timeout, check_same_thread=False)
                    conn.execute("PRAGMA busy_timeout=30000;")
                    cur = conn.execute(
                        "INSERT INTO tasks (url, operation, priority, created_at, leased_until)"
                        " VALUES (?, ?, ?, ?, 0.0)",
                        (url, operation, int(priority), time.strftime("%Y-%m-%dT%H:%M:%S")),
                    )
                    conn.commit()
                    return int(cur.lastrowid or 0)
            except sqlite3.OperationalError as exc:
                if "locked" in str(exc).lower() and attempt < max_attempts - 1:
                    time.sleep(random.uniform(0.01, 0.06) * (2 ** min(5, attempt)))
                    continue
                raise
            finally:
                if conn is not None:
                    conn.close()
        return 0

    def pop_task(self, max_attempts: int = 8) -> Optional[Dict[str, Any]]:
        for attempt in range(max_attempts):
            conn: Optional[sqlite3.Connection] = None
            try:
                with self._lock:
                    conn = sqlite3.connect(
                        self.db_path,
                        timeout=self.timeout,
                        isolation_level=None,
                        check_same_thread=False,
                    )
                    conn.execute("PRAGMA journal_mode=WAL;")
                    conn.execute("PRAGMA busy_timeout=30000;")
                    conn.execute("BEGIN IMMEDIATE;")
                    row = conn.execute(
                        "SELECT id, url, operation, status FROM tasks "
                        "WHERE status='pending' OR status LIKE 'retry:%' "
                        "ORDER BY priority DESC, id ASC LIMIT 1"
                    ).fetchone()
                    if not row:
                        conn.execute("COMMIT;")
                        return None
                    leased_until = time.time() + self.lease_timeout_sec
                    prev_retries = _extract_retry_count(str(row[3] or ""))
                    running_status = f"running:{prev_retries}" if prev_retries > 0 else "running"
                    conn.execute(
                        "UPDATE tasks SET status=?, leased_until=? WHERE id=?",
                        (running_status, leased_until, row[0]),
                    )
                    conn.execute("COMMIT;")
                    return {"id": int(row[0]), "url": row[1], "operation": row[2], "retries": prev_retries}
            except sqlite3.OperationalError as exc:
                if conn is not None:
                    _rollback_quietly(conn, "pop_task.OperationalError")
                if "locked" in str(exc).lower() and attempt < max_attempts - 1:
                    time.sleep(random.uniform(0.01, 0.06) * (2 ** min(5, attempt)))
                    continue
                raise
            except Exception:
                if conn is not None:
                    _rollback_quietly(conn, "pop_task.Exception")
                raise
            finally:
                if conn is not None:
                    conn.close()
        return None

    def complete_task(self, task_id: Union[int, str]) -> None:
        with self._lock:
            conn = sqlite3.connect(self.db_path, timeout=self.timeout, check_same_thread=False)
            try:
                conn.execute(
                    "UPDATE tasks SET status='completed', completed_at=?, leased_until=0.0 WHERE id=?",
                    (time.strftime("%Y-%m-%dT%H:%M:%S"), int(task_id)),
                )
                conn.commit()
            finally:
                conn.close()

    def fail_task(self, task_id: Union[int, str], max_retries: int = 3) -> None:
        with self._lock:
            for attempt_idx in range(3):
                conn = sqlite3.connect(
                    self.db_path,
                    timeout=self.timeout,
                    isolation_level=None,
                    check_same_thread=False,
                )
                try:
                    conn.execute("PRAGMA journal_mode=WAL;")
                    conn.execute("PRAGMA busy_timeout=30000;")
                    conn.execute("BEGIN IMMEDIATE;")
                    row = conn.execute("SELECT status FROM tasks WHERE id=?", (int(task_id),)).fetchone()
                    if not row:
                        conn.execute("COMMIT;")
                        return
                    attempt = _extract_retry_count(str(row[0] or "")) + 1
                    if attempt >= max_retries:
                        conn.execute("UPDATE tasks SET status='failed', leased_until=0.0 WHERE id=?", (int(task_id),))
                    else:
                        conn.execute(
                            "UPDATE tasks SET status=?, leased_until=0.0 WHERE id=?",
                            (f"retry:{attempt}", int(task_id)),
                        )
                    conn.execute("COMMIT;")
                    return
                except sqlite3.OperationalError as exc:
                    _rollback_quietly(conn, "fail_task.OperationalError")
                    if "locked" in str(exc).lower() and attempt_idx < 2:
                        continue
                    raise
                except Exception:
                    _rollback_quietly(conn, "fail_task.Exception")
                    raise
                finally:
                    conn.close()

    def heartbeat_task(self, task_id: Union[int, str], extend_sec: Optional[float] = None) -> bool:
        import math

        duration = self.lease_timeout_sec if extend_sec is None else float(extend_sec)
        if not (math.isfinite(duration) and duration > 0.0):
            raise ValueError(f"extend_sec must be finite and > 0, got {extend_sec!r}")
        new_expiry = time.time() + duration
        with self._lock:
            for attempt_idx in range(3):
                conn = sqlite3.connect(
                    self.db_path,
                    timeout=self.timeout,
                    isolation_level=None,
                    check_same_thread=False,
                )
                try:
                    conn.execute("PRAGMA journal_mode=WAL;")
                    conn.execute("PRAGMA busy_timeout=30000;")
                    conn.execute("BEGIN IMMEDIATE;")
                    row = conn.execute("SELECT status FROM tasks WHERE id=?", (int(task_id),)).fetchone()
                    if not row:
                        conn.execute("COMMIT;")
                        return False
                    status = str(row[0] or "")
                    if not (status == "running" or status.startswith("running:")):
                        conn.execute("COMMIT;")
                        return False
                    conn.execute("UPDATE tasks SET leased_until=? WHERE id=?", (new_expiry, int(task_id)))
                    conn.execute("COMMIT;")
                    return True
                except sqlite3.OperationalError as exc:
                    _rollback_quietly(conn, "heartbeat_task.OperationalError")
                    if "locked" in str(exc).lower() and attempt_idx < 2:
                        continue
                    raise
                except Exception:
                    _rollback_quietly(conn, "heartbeat_task.Exception")
                    raise
                finally:
                    conn.close()
        return False

    def reclaim_expired_leases(self, max_retries: int = 3) -> int:
        now = time.time()
        with self._lock:
            conn = sqlite3.connect(
                self.db_path,
                timeout=self.timeout,
                isolation_level=None,
                check_same_thread=False,
            )
            try:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA busy_timeout=30000;")
                conn.execute("BEGIN IMMEDIATE;")
                rows = conn.execute(
                    "SELECT id, status FROM tasks "
                    "WHERE (status='running' OR status LIKE 'running:%') "
                    "AND leased_until > 0.0 AND leased_until < ?",
                    (now,),
                ).fetchall()
                reclaimed = 0
                for tid, curr_status in rows:
                    new_retries = _extract_retry_count(str(curr_status or "")) + 1
                    if new_retries < max_retries:
                        conn.execute(
                            "UPDATE tasks SET status=?, leased_until=0.0 WHERE id=?",
                            (f"retry:{new_retries}", tid),
                        )
                    else:
                        conn.execute(
                            "UPDATE tasks SET status='failed:lease_expired', leased_until=0.0 WHERE id=?",
                            (tid,),
                        )
                    reclaimed += 1
                conn.execute("COMMIT;")
                return reclaimed
            except Exception:
                _rollback_quietly(conn, "reclaim_expired_leases")
                raise
            finally:
                conn.close()

    def get_task_status(self, task_id: Union[int, str]) -> Optional[str]:
        with self._lock:
            conn = sqlite3.connect(self.db_path, timeout=self.timeout, check_same_thread=False)
            try:
                row = conn.execute("SELECT status FROM tasks WHERE id=?", (int(task_id),)).fetchone()
                return str(row[0]) if row else None
            finally:
                conn.close()

    def count_pending(self) -> int:
        with self._lock:
            conn = sqlite3.connect(self.db_path, timeout=self.timeout, check_same_thread=False)
            try:
                row = conn.execute(
                    "SELECT COUNT(*) FROM tasks WHERE status='pending' OR status LIKE 'retry:%'"
                ).fetchone()
                return int(row[0]) if row else 0
            finally:
                conn.close()


class RedisTaskQueue(BaseTaskQueue):
    """Distributed Redis/Valkey priority queue using negated-priority ZSET + Hash + Lua ZPOPMIN."""

    POP_LUA_SCRIPT = """
    local pending_key = KEYS[1]
    local prefix = ARGV[1]
    local now_str = ARGV[2]
    local leased_until = ARGV[3] or "0.0"
    while true do
        local popped = redis.call('ZPOPMIN', pending_key, 1)
        if #popped == 0 then
            return nil
        end
        local task_id = popped[1]
        local task_hash = prefix .. task_id
        local curr_status = redis.call('HGET', task_hash, 'status') or 'pending'
        if curr_status ~= 'completed' and not string.match(curr_status, '^failed') then
            local new_status = 'running'
            local retry_num = string.match(curr_status, '^retry:(%d+)$')
            if retry_num then
                new_status = 'running:' .. retry_num
            end
            redis.call('HSET', task_hash, 'status', new_status, 'started_at', now_str, 'leased_until', leased_until)
            local url = redis.call('HGET', task_hash, 'url') or ''
            local op = redis.call('HGET', task_hash, 'operation') or ''
            return {task_id, url, op, new_status}
        end
    end
    """

    def __init__(
        self,
        uri: str = "redis://localhost:6379/0",
        namespace: str = "cortexa",
        prefix: Optional[str] = None,
        client: Optional[Any] = None,
        lease_timeout_sec: float = 60.0,
        **kwargs: Any,
    ) -> None:
        super().__init__(lease_timeout_sec=lease_timeout_sec)
        self.uri = uri
        self.namespace = prefix or namespace
        self.prefix = self.namespace
        self._pending_zset = f"{self.namespace}:tasks:pending"
        self._task_prefix = f"{self.namespace}:task:"
        self._lock = threading.RLock()

        if client is not None:
            self._client = client
        else:
            if not REDIS_AVAILABLE:
                raise ProviderUnavailableError("redis", "redis", "pip install redis")
            self._client = redis.Redis.from_url(uri, decode_responses=True, **kwargs)

    def _task_key(self, task_id: Union[int, str]) -> str:
        return f"{self._task_prefix}{task_id}"

    def init_queue(self) -> None:
        self._client.ping()

    def push_task(self, url: str, operation: str, priority: int = 0) -> str:
        task_id = uuid.uuid4().hex[:12]
        task_key = self._task_key(task_id)
        mapping = {
            "id": task_id,
            "url": url,
            "operation": operation,
            "priority": str(int(priority)),
            "status": "pending",
            "leased_until": "0.0",
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "completed_at": "",
            "retries": "0",
        }
        pipe = self._client.pipeline()
        pipe.hset(task_key, mapping=mapping)
        # Negated score so ZPOPMIN / ZRANGE 0 0 always returns highest priority first.
        pipe.zadd(self._pending_zset, {task_id: -float(priority)})
        pipe.execute()
        return task_id

    def pop_task(self) -> Optional[Dict[str, Any]]:
        now = time.time()
        now_str = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now))
        leased_until_str = str(now + self.lease_timeout_sec)

        if hasattr(self._client, "eval"):
            try:
                res = self._client.eval(
                    self.POP_LUA_SCRIPT,
                    1,
                    self._pending_zset,
                    self._task_prefix,
                    now_str,
                    leased_until_str,
                )
                if not res:
                    return None
                task_id = str(res[0])
                url = str(res[1]) if len(res) > 1 else ""
                op = str(res[2]) if len(res) > 2 else ""
                return {"id": task_id, "url": url, "operation": op}
            except (NotImplementedError, RuntimeError) as exc:
                if isinstance(exc, RuntimeError) and "EVAL" not in str(exc).upper():
                    raise
                logger.debug("Redis EVAL unavailable; falling back to optimistic ZREM loop: %s", exc)

        # Optimistic atomic ZREM claim fallback when server-side Lua EVAL is disabled
        for _ in range(32):
            items = self._client.zrange(self._pending_zset, 0, 0)
            if not items:
                return None
            task_id = str(items[0])
            removed = self._client.zrem(self._pending_zset, task_id)
            if int(removed or 0) == 1:
                task_key = self._task_key(task_id)
                data = self._client.hgetall(task_key)
                raw_status = str(data.get("status", "pending"))
                if raw_status == "completed" or raw_status.startswith("failed"):
                    continue
                prev_retries = _extract_retry_count(raw_status)
                new_status = f"running:{prev_retries}" if prev_retries > 0 else "running"
                self._client.hset(
                    task_key,
                    mapping={
                        "status": new_status,
                        "started_at": now_str,
                        "leased_until": leased_until_str,
                    },
                )
                return {
                    "id": task_id,
                    "url": str(data.get("url", "")),
                    "operation": str(data.get("operation", "")),
                }
        return None

    def complete_task(self, task_id: Union[int, str]) -> None:
        with self._lock:
            self._client.zrem(self._pending_zset, str(task_id))
            self._client.hset(
                self._task_key(task_id),
                mapping={
                    "status": "completed",
                    "completed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "leased_until": "0.0",
                },
            )

    def fail_task(self, task_id: Union[int, str], max_retries: int = 3) -> None:
        with self._lock:
            task_key = self._task_key(task_id)
            data = self._client.hgetall(task_key)
            if not data:
                return
            curr_status = str(data.get("status", ""))
            if curr_status == "completed" or curr_status.startswith("failed"):
                return
            retries = int(data.get("retries", 0)) + 1
            priority = float(data.get("priority", 0))
            if retries >= max_retries:
                self._client.zrem(self._pending_zset, str(task_id))
                self._client.hset(
                    task_key,
                    mapping={"status": "failed", "retries": str(retries), "leased_until": "0.0"},
                )
            else:
                pipe = self._client.pipeline()
                pipe.hset(
                    task_key,
                    mapping={"status": f"retry:{retries}", "retries": str(retries), "leased_until": "0.0"},
                )
                pipe.zadd(self._pending_zset, {str(task_id): -priority})
                pipe.execute()

    def heartbeat_task(self, task_id: Union[int, str], extend_sec: Optional[float] = None) -> bool:
        import math

        duration = self.lease_timeout_sec if extend_sec is None else float(extend_sec)
        if not (math.isfinite(duration) and duration > 0.0):
            raise ValueError(f"extend_sec must be finite and > 0, got {extend_sec!r}")
        with self._lock:
            task_key = self._task_key(task_id)
            data = self._client.hgetall(task_key)
            if not data:
                return False
            status = str(data.get("status", ""))
            if not (status == "running" or status.startswith("running:")):
                return False
            self._client.hset(task_key, "leased_until", str(time.time() + duration))
            return True

    def reclaim_expired_leases(self, max_retries: int = 3) -> int:
        with self._lock:
            now = time.time()
            pattern = f"{self._task_prefix}*"
            if hasattr(self._client, "scan_iter"):
                task_keys = list(self._client.scan_iter(pattern))
            elif hasattr(self._client, "keys"):
                task_keys = list(self._client.keys(pattern))
            else:
                task_keys = []

            reclaimed = 0
            for task_key in task_keys:
                data = self._client.hgetall(task_key)
                if not data:
                    continue
                status = str(data.get("status", ""))
                if not (status == "running" or status.startswith("running:")):
                    continue
                try:
                    leased_until = float(data.get("leased_until", 0.0) or 0.0)
                except (ValueError, TypeError) as conv_exc:
                    logger.debug("Invalid leased_until in %s: %s", task_key, conv_exc)
                    leased_until = 0.0

                if 0.0 < leased_until < now:
                    tid = str(data.get("id") or task_key.split(":")[-1])
                    retries = max(_extract_retry_count(status), int(data.get("retries", 0) or 0)) + 1
                    priority = float(data.get("priority", 0) or 0)
                    if retries < max_retries:
                        pipe = self._client.pipeline()
                        pipe.hset(
                            task_key,
                            mapping={
                                "status": f"retry:{retries}",
                                "retries": str(retries),
                                "leased_until": "0.0",
                            },
                        )
                        pipe.zadd(self._pending_zset, {tid: -priority})
                        pipe.execute()
                    else:
                        self._client.zrem(self._pending_zset, tid)
                        self._client.hset(
                            task_key,
                            mapping={
                                "status": "failed:lease_expired",
                                "retries": str(retries),
                                "leased_until": "0.0",
                            },
                        )
                    reclaimed += 1
            return reclaimed

    def get_task_status(self, task_id: Union[int, str]) -> Optional[str]:
        data = self._client.hgetall(self._task_key(task_id))
        return str(data["status"]) if data and "status" in data else None

    def count_pending(self) -> int:
        return int(self._client.zcard(self._pending_zset))

    def close(self) -> None:
        if hasattr(self._client, "close"):
            self._client.close()


class PostgresTaskQueue(BaseTaskQueue):
    """Enterprise relational distributed task queue backed by PostgreSQL FOR UPDATE SKIP LOCKED."""

    def __init__(
        self,
        uri: str = "postgresql://postgres:postgres@localhost:5432/cortexa",
        conn_pool: Optional[Any] = None,
        pool: Optional[Any] = None,
        lease_timeout_sec: float = 60.0,
        **kwargs: Any,
    ) -> None:
        super().__init__(lease_timeout_sec=lease_timeout_sec)
        self.uri = uri
        self.kwargs = kwargs
        self._lock = threading.RLock()
        resolved_pool = conn_pool if conn_pool is not None else pool
        if resolved_pool is not None:
            self._pool = resolved_pool
        else:
            if not POSTGRES_AVAILABLE:
                raise ProviderUnavailableError("postgresql", "psycopg2", "pip install psycopg2-binary")
            self._pool = None

    def _get_connection(self) -> Any:
        with self._lock:
            if self._pool is None:
                self._pool = psycopg2_pool.ThreadedConnectionPool(1, 10, self.uri, **self.kwargs)
            return self._pool.getconn()

    def _release_connection(self, conn: Any) -> None:
        if self._pool is not None and conn is not None:
            self._pool.putconn(conn)

    def init_queue(self) -> None:
        with self._lock:
            conn = self._get_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute(POSTGRES_TASK_QUEUE_SCHEMA)
                conn.commit()
            except Exception:
                _pg_rollback_quietly(conn, "PostgresTaskQueue.init_queue")
                raise
            finally:
                self._release_connection(conn)

    def push_task(self, url: str, operation: str, priority: int = 0) -> int:
        with self._lock:
            conn = self._get_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO tasks (url, operation, priority, leased_until)"
                        " VALUES (%s, %s, %s, 0.0) RETURNING id;",
                        (url, operation, int(priority)),
                    )
                    task_id = cur.fetchone()[0]
                conn.commit()
                return int(task_id)
            except Exception:
                _pg_rollback_quietly(conn, "PostgresTaskQueue.push_task")
                raise
            finally:
                self._release_connection(conn)

    def pop_task(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            conn = self._get_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT id, url, operation, status "
                        "FROM tasks "
                        "WHERE status = 'pending' OR status LIKE 'retry:%%' "
                        "ORDER BY priority DESC, id ASC "
                        "FOR UPDATE SKIP LOCKED "
                        "LIMIT 1;"
                    )
                    row = cur.fetchone()
                    if not row:
                        conn.commit()
                        return None
                    task_id, url, operation, status = row[0], row[1], row[2], str(row[3] or "")
                    leased_until = time.time() + self.lease_timeout_sec
                    prev_retries = _extract_retry_count(status)
                    running_status = f"running:{prev_retries}" if prev_retries > 0 else "running"
                    cur.execute(
                        "UPDATE tasks SET status=%s, leased_until=%s WHERE id=%s;",
                        (running_status, leased_until, task_id),
                    )
                conn.commit()
                return {"id": int(task_id), "url": url, "operation": operation, "retries": prev_retries}
            except Exception:
                _pg_rollback_quietly(conn, "PostgresTaskQueue.pop_task")
                raise
            finally:
                self._release_connection(conn)

    def complete_task(self, task_id: Union[int, str]) -> None:
        with self._lock:
            conn = self._get_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE tasks SET status='completed', completed_at=NOW(), leased_until=0.0 WHERE id=%s;",
                        (int(task_id),),
                    )
                conn.commit()
            except Exception:
                _pg_rollback_quietly(conn, "PostgresTaskQueue.complete_task")
                raise
            finally:
                self._release_connection(conn)

    def fail_task(self, task_id: Union[int, str], max_retries: int = 3) -> None:
        with self._lock:
            conn = self._get_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT status FROM tasks WHERE id = %s;", (int(task_id),))
                    row = cur.fetchone()
                    if not row:
                        conn.commit()
                        return
                    attempt = _extract_retry_count(str(row[0] or "")) + 1
                    if attempt >= max_retries:
                        cur.execute(
                            "UPDATE tasks SET status='failed', leased_until=0.0 WHERE id=%s;",
                            (int(task_id),),
                        )
                    else:
                        cur.execute(
                            "UPDATE tasks SET status=%s, leased_until=0.0 WHERE id=%s;",
                            (f"retry:{attempt}", int(task_id)),
                        )
                conn.commit()
            except Exception:
                _pg_rollback_quietly(conn, "PostgresTaskQueue.fail_task")
                raise
            finally:
                self._release_connection(conn)

    def heartbeat_task(self, task_id: Union[int, str], extend_sec: Optional[float] = None) -> bool:
        import math

        duration = self.lease_timeout_sec if extend_sec is None else float(extend_sec)
        if not (math.isfinite(duration) and duration > 0.0):
            raise ValueError(f"extend_sec must be finite and > 0, got {extend_sec!r}")
        new_leased_until = time.time() + duration
        with self._lock:
            conn = self._get_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT status FROM tasks WHERE id = %s;", (int(task_id),))
                    row = cur.fetchone()
                    if not row:
                        conn.commit()
                        return False
                    status = str(row[0] or "")
                    if not (status == "running" or status.startswith("running:")):
                        conn.commit()
                        return False
                    cur.execute(
                        "UPDATE tasks SET leased_until=%s WHERE id=%s;",
                        (new_leased_until, int(task_id)),
                    )
                conn.commit()
                return True
            except Exception:
                _pg_rollback_quietly(conn, "PostgresTaskQueue.heartbeat_task")
                raise
            finally:
                self._release_connection(conn)

    def reclaim_expired_leases(self, max_retries: int = 3) -> int:
        now = time.time()
        with self._lock:
            conn = self._get_connection()
            try:
                reclaimed = 0
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT id, status FROM tasks "
                        "WHERE (status = 'running' OR status LIKE 'running:%%') "
                        "AND leased_until > 0.0 AND leased_until < %s "
                        "FOR UPDATE SKIP LOCKED;",
                        (now,),
                    )
                    rows = cur.fetchall()
                    for tid, st in rows:
                        retries = _extract_retry_count(str(st or "")) + 1
                        if retries < max_retries:
                            cur.execute(
                                "UPDATE tasks SET status=%s, leased_until=0.0 WHERE id=%s;",
                                (f"retry:{retries}", tid),
                            )
                        else:
                            cur.execute(
                                "UPDATE tasks SET status='failed:lease_expired', leased_until=0.0 WHERE id=%s;",
                                (tid,),
                            )
                        reclaimed += 1
                conn.commit()
                return reclaimed
            except Exception:
                _pg_rollback_quietly(conn, "PostgresTaskQueue.reclaim_expired_leases")
                raise
            finally:
                self._release_connection(conn)

    def get_task_status(self, task_id: Union[int, str]) -> Optional[str]:
        with self._lock:
            conn = self._get_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT status FROM tasks WHERE id = %s;", (int(task_id),))
                    row = cur.fetchone()
                    return str(row[0]) if row else None
            except Exception:
                _pg_rollback_quietly(conn, "PostgresTaskQueue.get_task_status")
                raise
            finally:
                _pg_rollback_quietly(conn, "PostgresTaskQueue.get_task_status.cleanup")
                self._release_connection(conn)

    def count_pending(self) -> int:
        with self._lock:
            conn = self._get_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT COUNT(*) FROM tasks WHERE status='pending' OR status LIKE 'retry:%%';")
                    row = cur.fetchone()
                    return int(row[0]) if row else 0
            except Exception:
                _pg_rollback_quietly(conn, "PostgresTaskQueue.count_pending")
                raise
            finally:
                _pg_rollback_quietly(conn, "PostgresTaskQueue.count_pending.cleanup")
                self._release_connection(conn)

    def close(self) -> None:
        if self._pool is not None and hasattr(self._pool, "closeall"):
            self._pool.closeall()


def create_task_queue(
    connection_uri: Optional[str] = None,
    lease_timeout_sec: float = 60.0,
    **kwargs: Any,
) -> BaseTaskQueue:
    """Factory routing queue backend based on explicit URI or environment precedence."""
    resolved = (
        connection_uri
        or os.environ.get("CORTEXA_QUEUE_URI")
        or os.environ.get("BP_QUEUE_URI")
        or os.environ.get("REDIS_URL")
        or os.environ.get("DATABASE_URL")
        or "sqlite:///cortexa_tasks.db"
    ).strip()

    if resolved.startswith(("redis://", "rediss://")):
        return RedisTaskQueue(uri=resolved, lease_timeout_sec=lease_timeout_sec, **kwargs)
    if resolved.startswith(("postgres://", "postgresql://")):
        return PostgresTaskQueue(uri=resolved, lease_timeout_sec=lease_timeout_sec, **kwargs)
    return SQLiteTaskQueue(db_path=resolved, lease_timeout_sec=lease_timeout_sec, **kwargs)


class TaskQueueRepository:
    """Thread-safe queue manager maintaining URI-keyed instances and legacy 2-arg contracts."""

    def __init__(self, default_uri: str = "sqlite:///cortexa_tasks.db", lease_timeout_sec: float = 60.0) -> None:
        self.default_uri = default_uri
        self.lease_timeout_sec = float(lease_timeout_sec)
        self._queues: Dict[str, BaseTaskQueue] = {}
        self._lock = threading.RLock()

    def get_queue(self, uri_or_path: Optional[str] = None, **kwargs: Any) -> BaseTaskQueue:
        target = uri_or_path or self.default_uri
        with self._lock:
            if target not in self._queues:
                lt = float(kwargs.pop("lease_timeout_sec", self.lease_timeout_sec))
                self._queues[target] = create_task_queue(target, lease_timeout_sec=lt, **kwargs)
            return self._queues[target]

    def init_queue(self, uri_or_path: Optional[str] = None) -> None:
        self.get_queue(uri_or_path).init_queue()

    def push_task(
        self, uri_or_path: str, url: str, operation: str, priority: int = 0
    ) -> Union[int, str]:
        return self.get_queue(uri_or_path).push_task(url=url, operation=operation, priority=priority)

    def pop_task(self, uri_or_path: str) -> Optional[Dict[str, Any]]:
        return self.get_queue(uri_or_path).pop_task()

    def complete_task(self, uri_or_path: str, task_id: Union[int, str]) -> None:
        self.get_queue(uri_or_path).complete_task(task_id)

    def fail_task(self, uri_or_path: str, task_id: Union[int, str], max_retries: int = 3) -> None:
        self.get_queue(uri_or_path).fail_task(task_id, max_retries=max_retries)

    def heartbeat_task(
        self, uri_or_path: str, task_id: Union[int, str], extend_sec: Optional[float] = None
    ) -> bool:
        return self.get_queue(uri_or_path).heartbeat_task(task_id, extend_sec=extend_sec)

    def reclaim_expired_leases(self, uri_or_path: Optional[str] = None, max_retries: int = 3) -> int:
        return self.get_queue(uri_or_path).reclaim_expired_leases(max_retries=max_retries)
