"""Per-Host TCP/TLS Keep-Alive Connection Pool with Idle Eviction & Header Order Preservation."""
from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse


@dataclass
class PooledConnectionSlot:
    slot_id: str
    origin_key: Tuple[str, str, int, str, str]
    created_at: float
    last_used_at: float
    reuse_count: int = 0
    in_use: bool = False
    session: Any = None


class KeepAliveConnectionPool:
    """Manages warm persistent HTTP/TLS connection slots per origin and proxy."""

    CANONICAL_CHROME_HEADER_ORDER: Tuple[str, ...] = (
        "Host",
        "Connection",
        "sec-ch-ua",
        "sec-ch-ua-mobile",
        "sec-ch-ua-platform",
        "Upgrade-Insecure-Requests",
        "User-Agent",
        "Accept",
        "Sec-Fetch-Site",
        "Sec-Fetch-Mode",
        "Sec-Fetch-User",
        "Sec-Fetch-Dest",
        "Accept-Encoding",
        "Accept-Language",
        "Cookie",
    )

    def __init__(
        self,
        max_per_host: int = 6,
        idle_ttl_sec: float = 60.0,
        session_factory: Optional[Callable[[Tuple[str, str, int, str, str]], Any]] = None,
        create_live_session: bool = False,
    ) -> None:
        if max_per_host < 1 or idle_ttl_sec <= 0.0:
            raise ValueError("max_per_host >= 1 and idle_ttl_sec > 0 required")
        self.max_per_host = int(max_per_host)
        self.idle_ttl_sec = float(idle_ttl_sec)
        self._session_factory = session_factory
        self._create_live_session = bool(create_live_session)
        self._pools: Dict[Tuple[str, str, int, str, str], List[PooledConnectionSlot]] = {}
        self._seq = 0
        self.total_acquisitions = 0
        self.warm_reuses = 0

    def _build_session(self, key: Tuple[str, str, int, str, str]) -> Any:
        if self._session_factory is not None:
            return self._session_factory(key)
        if self._create_live_session:
            import requests
            sess = requests.Session()
            if key[3] and key[3] != "direct":
                sess.proxies.update({"http": key[3], "https": key[3]})
            return sess
        return None

    @staticmethod
    def _close_slot_session(slot: PooledConnectionSlot) -> None:
        sess = slot.session
        slot.session = None
        if sess is not None and hasattr(sess, "close"):
            sess.close()

    def evict_expired(self, now: Optional[float] = None) -> int:
        """Sweep all origin buckets and close expired idle connection slots."""
        cur = time.monotonic() if now is None else float(now)
        evicted = 0
        empty_keys: List[Tuple[str, str, int, str, str]] = []
        for orig_key, slots in self._pools.items():
            kept: List[PooledConnectionSlot] = []
            for slot in slots:
                if not slot.in_use and (cur - slot.last_used_at) >= self.idle_ttl_sec:
                    self._close_slot_session(slot)
                    evicted += 1
                else:
                    kept.append(slot)
            if kept:
                self._pools[orig_key] = kept
            else:
                empty_keys.append(orig_key)
        for k in empty_keys:
            self._pools.pop(k, None)
        return evicted

    def close_all(self) -> int:
        """Close every pooled session across all origins."""
        closed = 0
        for slots in self._pools.values():
            for slot in slots:
                self._close_slot_session(slot)
                closed += 1
        self._pools.clear()
        return closed

    @staticmethod
    def build_origin_key(
        url: str,
        proxy_url: Optional[str] = None,
        impersonate: str = "chrome124",
    ) -> Tuple[str, str, int, str, str]:
        parsed = urlparse(url)
        scheme = (parsed.scheme or "https").lower()
        host = (parsed.hostname or "localhost").lower()
        port = int(parsed.port or (443 if scheme == "https" else 80))
        return (scheme, host, port, str(proxy_url or "direct"), str(impersonate).lower())

    def acquire_slot(
        self,
        url: str,
        proxy_url: Optional[str] = None,
        impersonate: str = "chrome124",
        now: Optional[float] = None,
    ) -> PooledConnectionSlot:
        cur = time.monotonic() if now is None else float(now)
        if len(self._pools) > 64:
            self.evict_expired(now=cur)
        key = self.build_origin_key(url, proxy_url=proxy_url, impersonate=impersonate)
        slots = self._pools.setdefault(key, [])
        kept: List[PooledConnectionSlot] = []
        for s in slots:
            if s.in_use or (cur - s.last_used_at) < self.idle_ttl_sec:
                kept.append(s)
            else:
                self._close_slot_session(s)
        slots[:] = kept

        self.total_acquisitions += 1
        for slot in slots:
            if not slot.in_use:
                slot.in_use = True
                slot.last_used_at = cur
                slot.reuse_count += 1
                self.warm_reuses += 1
                return slot

        if len(slots) >= self.max_per_host:
            raise RuntimeError(f"Keep-Alive pool exhausted for origin {key[1]} (max_per_host={self.max_per_host})")

        self._seq += 1
        new_slot = PooledConnectionSlot(
            slot_id=f"slot_{self._seq}",
            origin_key=key,
            created_at=cur,
            last_used_at=cur,
            reuse_count=0,
            in_use=True,
            session=self._build_session(key),
        )
        slots.append(new_slot)
        return new_slot

    def release_slot(self, slot: PooledConnectionSlot, now: Optional[float] = None) -> None:
        cur = time.monotonic() if now is None else float(now)
        slot.in_use = False
        slot.last_used_at = cur

    def order_headers_canonically(self, headers: Dict[str, str]) -> List[Tuple[str, str]]:
        by_lower = {k.lower(): (k, str(v)) for k, v in headers.items()}
        ordered: List[Tuple[str, str]] = []
        seen_lower = set()

        for canonical_key in self.CANONICAL_CHROME_HEADER_ORDER:
            low = canonical_key.lower()
            if low in by_lower:
                ordered.append((canonical_key, by_lower[low][1]))
                seen_lower.add(low)

        for low, (orig_k, val) in sorted(by_lower.items()):
            if low not in seen_lower:
                ordered.append((orig_k, val))

        return ordered

