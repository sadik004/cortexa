"""Redis Sorted Set (ZADD/ZPOPMIN) Distributed Frontier & Redis Streams (XADD/XREAD) Event Bus."""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple, Union

_logger = logging.getLogger(__name__)
_SHARED_REDIS_STATE: Dict[str, Dict[str, Any]] = {}


class RedisDistributedFrontierAndStreamBus:
    """Supports redis-py when connected or deterministic in-memory RESP state with ZSET frontier and Streams."""

    def __init__(
        self,
        redis_url: str = "redis://localhost:6379/0",
        connect_timeout: float = 0.2,
        allow_in_memory_fallback: bool = True,
    ) -> None:
        self.redis_url = str(redis_url or "redis://localhost:6379/0")
        self.allow_in_memory_fallback = bool(allow_in_memory_fallback)
        self._client: Any = None
        self._backend = "memory_resp"
        self.warnings: List[str] = []

        state = _SHARED_REDIS_STATE.setdefault(
            self.redis_url,
            {"kv": {}, "sets": {}, "zsets": {}, "streams": {}},
        )
        self._kv: Dict[str, Tuple[str, Optional[float]]] = state["kv"]
        self._sets: Dict[str, Set[str]] = state["sets"]
        self._zsets: Dict[str, Dict[str, float]] = state["zsets"]
        self._streams: Dict[str, List[Tuple[str, Dict[str, str]]]] = state["streams"]

        if self.redis_url.startswith(("redis://", "rediss://")) and "memory" not in self.redis_url:
            try:
                redis_mod = __import__("redis")
                c = redis_mod.Redis.from_url(
                    self.redis_url, socket_connect_timeout=connect_timeout, decode_responses=True
                )
                c.ping()
                self._client = c
                self._backend = "redis_py"
            except Exception as exc:
                self._client = None
                msg = f"FALLBACK_IN_MEMORY_REDIS: Failed connecting to {self.redis_url}: {exc}"
                _logger.warning(msg)
                self.warnings.append(msg)
                if not self.allow_in_memory_fallback:
                    raise ConnectionError(msg) from exc

    @property
    def backend(self) -> str:
        return self._backend

    def push_frontier_url(self, frontier_key: str, url: str, priority_score: float) -> bool:
        # [AI_SLOT_START: REDIS_ZADD_FRONTIER_WITH_DEDUP_SET]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Check seen set `{frontier_key}:seen` via `SADD`. If `url` was already seen, return `False`.
        # 2. Insert `url` into Sorted Set `frontier_key` with negated score `-float(priority_score)` so `ZPOPMIN` pops highest priority first.
        seen_key = f"{frontier_key}:seen"
        u_str = str(url).strip()
        if not u_str:
            return False
        neg_score = -float(priority_score)
        if self._client is not None:
            if int(self._client.sadd(seen_key, u_str)) == 0:
                return False
            self._client.zadd(frontier_key, {u_str: neg_score})
            return True

        seen = self._sets.setdefault(seen_key, set())
        if u_str in seen:
            return False
        seen.add(u_str)
        zset = self._zsets.setdefault(frontier_key, {})
        zset[u_str] = neg_score
        return True
        # [AI_SLOT_END: REDIS_ZADD_FRONTIER_WITH_DEDUP_SET]

    def pop_frontier_urls(self, frontier_key: str, count: int = 1) -> List[Tuple[str, float]]:
        # [AI_SLOT_START: REDIS_ZPOPMIN_HIGHEST_PRIORITY]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Pop `count` minimum-score members from `frontier_key` via `ZPOPMIN`.
        # 2. Convert negated score `-s` back to positive `priority_score = round(-s, 6)`.
        n = max(1, int(count))
        if self._client is not None:
            popped = self._client.zpopmin(frontier_key, count=n)
            return [(str(m), round(-float(s), 6)) for m, s in popped]

        zset = self._zsets.get(frontier_key, {})
        if not zset:
            return []
        ordered = sorted(zset.items(), key=lambda kv: (kv[1], kv[0]))[:n]
        for member, _ in ordered:
            zset.pop(member, None)
        return [(member, round(-score, 6)) for member, score in ordered]
        # [AI_SLOT_END: REDIS_ZPOPMIN_HIGHEST_PRIORITY]

    def frontier_size(self, frontier_key: str) -> int:
        if self._client is not None:
            return int(self._client.zcard(frontier_key))
        return len(self._zsets.get(frontier_key, {}))

    def xadd_event(self, stream_key: str, fields: Mapping[str, Any], maxlen: int = 1000) -> str:
        str_fields = {str(k): str(v) for k, v in fields.items()}
        if self._client is not None:
            return str(self._client.xadd(stream_key, str_fields, maxlen=int(maxlen)))
        entries = self._streams.setdefault(stream_key, [])
        eid = f"{int(time.time() * 1000)}-{len(entries)}"
        entries.append((eid, str_fields))
        if len(entries) > int(maxlen):
            del entries[: len(entries) - int(maxlen)]
        return eid

    def xread_events(self, stream_key: str, count: int = 100) -> List[Tuple[str, Dict[str, str]]]:
        if self._client is not None:
            raw = self._client.xrange(stream_key, count=int(count))
            return [(str(eid), dict(data)) for eid, data in raw]
        return list(self._streams.get(stream_key, [])[: int(count)])

