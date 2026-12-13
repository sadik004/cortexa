"""Distributed Thread-Safe Browser-to-HTTP Clearance Lease & Session Promotion Bridge."""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import threading
import time
from typing import Any, Awaitable, Callable, Dict, Optional
from urllib.parse import urlparse

from cortexa.contracts.clearance import ClearanceLease

logger = logging.getLogger(__name__)


class BrowserClearanceBridge:
    """Thread-safe cross-worker lease manager coordinating 1-Browser -> N-HTTP promotion."""

    CHALLENGE_MARKERS = (
        "cf-mitigated",
        "cf-turnstile",
        "just a moment...",
        "attention required! | cloudflare",
        "datadome",
        "dd_cid",
        "pardon our interruption",
        "_abck",
        "x-kpsdk-ct",
    )

    def __init__(
        self,
        default_ttl_seconds: float = 1800.0,
        proxy_rotator: Optional[Any] = None,
        shared_store: Optional[Any] = None,
    ) -> None:
        self.default_ttl_seconds = float(default_ttl_seconds)
        self.proxy_rotator = proxy_rotator
        self.shared_store = shared_store
        self._leases: Dict[str, ClearanceLease] = {}
        self._lock = threading.Lock()
        self.stats: Dict[str, int] = {
            "fast_http_hits": 0,
            "challenge_escalations": 0,
            "promoted_http_reuses": 0,
        }

    @staticmethod
    def extract_domain(domain_or_url: str) -> str:
        raw = (domain_or_url or "").strip()
        if not raw:
            return "localhost"
        if "://" not in raw:
            raw = f"http://{raw}"
        return (urlparse(raw).hostname or "localhost").lower()

    _extract_domain = extract_domain

    @staticmethod
    def _store_keys(domain: str) -> tuple[str, str]:
        return (f"cortexa:lease:{domain}", f"bp:lease:{domain}")

    @staticmethod
    def _serialize_lease(lease: ClearanceLease) -> Dict[str, Any]:
        return {
            "domain": lease.domain.lower(),
            "cookies": dict(lease.cookies),
            "headers": dict(lease.headers),
            "proxy_url": lease.proxy_url,
            "tls_impersonate": getattr(lease, "tls_impersonate", "chrome124"),
            "acquired_at": float(lease.acquired_at),
            "ttl_seconds": float(lease.ttl_seconds),
            "reuse_count": int(lease.reuse_count),
        }

    def _deserialize_lease(self, raw_data: Any, fallback_domain: str) -> Optional[ClearanceLease]:
        data: Optional[Dict[str, Any]] = None
        if isinstance(raw_data, bytes):
            raw_data = raw_data.decode("utf-8", errors="ignore")
        if isinstance(raw_data, str):
            try:
                loaded = json.loads(raw_data)
                if isinstance(loaded, dict):
                    data = loaded
            except json.JSONDecodeError as exc:
                logger.debug("Ignoring malformed lease JSON for %s: %s", fallback_domain, exc)
                return None
        elif isinstance(raw_data, dict):
            data = raw_data

        if not data:
            return None
        try:
            return ClearanceLease(
                domain=str(data.get("domain") or fallback_domain).lower(),
                cookies=dict(data.get("cookies") or {}),
                headers=dict(data.get("headers") or {}),
                proxy_url=data.get("proxy_url"),
                tls_impersonate=str(data.get("tls_impersonate") or "chrome124"),
                acquired_at=float(data.get("acquired_at", time.time())),
                ttl_seconds=float(data.get("ttl_seconds", self.default_ttl_seconds)),
                reuse_count=int(data.get("reuse_count", 0)),
            )
        except (TypeError, ValueError) as exc:
            logger.debug("Invalid ClearanceLease payload for %s: %s", fallback_domain, exc)
            return None

    def _read_shared_raw(self, key: str) -> Any:
        if self.shared_store is None:
            return None
        try:
            if isinstance(self.shared_store, dict):
                return self.shared_store.get(key)
            if hasattr(self.shared_store, "get"):
                return self.shared_store.get(key)
        except Exception as exc:
            logger.warning("Failed reading shared_store key %s: %s", key, exc)
        return None

    def _write_shared_json(self, key: str, json_str: str, ttl_seconds: Optional[float] = None) -> None:
        if self.shared_store is None:
            return
        try:
            if isinstance(self.shared_store, dict):
                self.shared_store[key] = json_str
            elif hasattr(self.shared_store, "set"):
                set_fn = self.shared_store.set
                if ttl_seconds is not None:
                    try:
                        sig = inspect.signature(set_fn)
                        if "ex" in sig.parameters:
                            set_fn(key, json_str, ex=max(1, int(ttl_seconds)))
                            return
                    except (ValueError, TypeError) as sig_exc:
                        logger.debug("Could not inspect shared_store.set signature: %s", sig_exc)
                set_fn(key, json_str)
        except Exception as exc:
            logger.warning("Failed writing shared_store key %s: %s", key, exc)

    def _delete_shared_key(self, key: str) -> None:
        if self.shared_store is None:
            return
        try:
            if isinstance(self.shared_store, dict):
                self.shared_store.pop(key, None)
            elif hasattr(self.shared_store, "delete"):
                self.shared_store.delete(key)
        except Exception as exc:
            logger.warning("Failed deleting shared_store key %s: %s", key, exc)

    def get_valid_lease(self, url: str, now: Optional[float] = None) -> Optional[ClearanceLease]:
        domain = self.extract_domain(url)
        with self._lock:
            lease = self._leases.get(domain)
            if lease is not None and not lease.is_expired(now):
                return lease
            if lease is not None:
                del self._leases[domain]

            if self.shared_store is not None:
                for key in self._store_keys(domain):
                    raw = self._read_shared_raw(key)
                    if not raw:
                        continue
                    candidate = self._deserialize_lease(raw, domain)
                    if candidate is not None and not candidate.is_expired(now):
                        self._leases[domain] = candidate
                        return candidate
                    if candidate is not None and candidate.is_expired(now):
                        self._delete_shared_key(key)
            return None

    def store_lease(self, lease: ClearanceLease) -> None:
        domain = self.extract_domain(lease.domain)
        with self._lock:
            self._leases[domain] = lease
            if self.shared_store is not None:
                json_str = json.dumps(self._serialize_lease(lease))
                for key in self._store_keys(domain):
                    self._write_shared_json(key, json_str, ttl_seconds=lease.ttl_seconds)

    def invalidate_lease(self, url: str) -> None:
        domain = self.extract_domain(url)
        with self._lock:
            self._leases.pop(domain, None)
            if self.shared_store is not None:
                for key in self._store_keys(domain):
                    self._delete_shared_key(key)

    def export_leases(self, now: Optional[float] = None) -> Dict[str, Dict[str, Any]]:
        """Thread-safely exports all non-expired leases as JSON-serializable dicts."""
        with self._lock:
            exported: Dict[str, Dict[str, Any]] = {}
            for domain, lease in list(self._leases.items()):
                if not lease.is_expired(now):
                    exported[domain] = self._serialize_lease(lease)
                else:
                    self._leases.pop(domain, None)
            return exported

    def import_leases(self, payload: Dict[str, Dict[str, Any]], now: Optional[float] = None) -> int:
        """Thread-safely imports valid non-expired leases keeping newest acquired_at per domain."""
        imported = 0
        with self._lock:
            for domain, raw in payload.items():
                lease = self._deserialize_lease(raw, self.extract_domain(domain))
                if lease is not None and not lease.is_expired(now):
                    dom_key = self.extract_domain(lease.domain)
                    existing = self._leases.get(dom_key)
                    if existing is None or lease.acquired_at >= existing.acquired_at:
                        self._leases[dom_key] = lease
                        imported += 1
        return imported

    def is_challenge_response(
        self,
        status_code: int,
        headers: Optional[Dict[str, str]] = None,
        body: str = "",
    ) -> bool:
        hdrs_low = {k.lower(): str(v).lower() for k, v in (headers or {}).items()}
        if "cf-mitigated" in hdrs_low or "x-datadome" in hdrs_low:
            return True
        if int(status_code) in (403, 429, 503):
            body_l = (body or "")[:8192].lower()
            if any(m in body_l for m in self.CHALLENGE_MARKERS) or int(status_code) == 403:
                return True
        return False

    def _get_domain_lock(self, domain: str) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        loop_id = id(loop)
        with self._lock:
            locks_map = getattr(self, "_domain_async_locks", None)
            if locks_map is None:
                locks_map = {}
                self._domain_async_locks = locks_map
            loop_locks = locks_map.setdefault(loop_id, {})
            lock = loop_locks.get(domain)
            if lock is None:
                lock = asyncio.Lock()
                loop_locks[domain] = lock
            return lock

    @staticmethod
    async def _invoke_http_fetcher(
        http_fetcher: Callable[..., Awaitable[Dict[str, Any]]],
        url: str,
        headers: Dict[str, str],
        proxy: Optional[str],
        tls_impersonate: str,
    ) -> Dict[str, Any]:
        sig = inspect.signature(http_fetcher)
        params = list(sig.parameters.values())
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
        pos_count = sum(
            1 for p in params if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        )
        if has_varargs or pos_count >= 4:
            return await http_fetcher(url, headers, proxy, tls_impersonate)
        if pos_count == 3:
            return await http_fetcher(url, headers, proxy)
        return await http_fetcher(url, headers)

    async def fetch_with_promotion(
        self,
        url: str,
        http_fetcher: Callable[..., Awaitable[Dict[str, Any]]],
        browser_clearance_solver: Callable[[str], Awaitable[ClearanceLease]],
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        lease = self.get_valid_lease(url)
        req_headers = lease.build_request_headers(extra_headers) if lease else dict(extra_headers or {})
        proxy = lease.proxy_url if lease else None
        tls_impersonate = getattr(lease, "tls_impersonate", "chrome124") if lease else "chrome124"

        resp = await self._invoke_http_fetcher(http_fetcher, url, req_headers, proxy, tls_impersonate)
        status = int(resp.get("status", 200))
        resp_headers = resp.get("headers") or {}
        body = str(resp.get("body", ""))
        rtt_ms = float(resp.get("rtt_ms", 200.0))

        if not self.is_challenge_response(status, resp_headers, body):
            if self.proxy_rotator is not None and proxy is not None:
                self.proxy_rotator.report_success(proxy, latency_ms=rtt_ms)
            if lease is not None:
                lease.reuse_count += 1
                self.stats["promoted_http_reuses"] += 1
            else:
                self.stats["fast_http_hits"] += 1
            return {
                **resp,
                "execution_tier": "HTTP_WITH_PROMOTED_CLEARANCE" if lease else "HTTP_FAST",
                "clearance_reused": lease is not None,
                "tls_impersonate": tls_impersonate,
            }

        if self.proxy_rotator is not None and proxy is not None:
            self.proxy_rotator.report_failure(proxy, is_challenge=True, latency_ms=rtt_ms)
        self.stats["challenge_escalations"] += 1

        domain = self.extract_domain(url)
        dom_lock = self._get_domain_lock(domain)
        async with dom_lock:
            existing_lease = self.get_valid_lease(url)
            if existing_lease is not None and lease is not None and existing_lease is lease:
                self.invalidate_lease(url)
                existing_lease = None
            if existing_lease is not None:
                new_lease = existing_lease
            else:
                new_lease = await browser_clearance_solver(url)
                if not new_lease.is_expired():
                    self.store_lease(new_lease)

        promoted_headers = new_lease.build_request_headers(extra_headers)
        promoted_tls = getattr(new_lease, "tls_impersonate", "chrome124") or "chrome124"
        retry_resp = await self._invoke_http_fetcher(
            http_fetcher, url, promoted_headers, new_lease.proxy_url, promoted_tls
        )
        retry_status = int(retry_resp.get("status", 200))
        retry_rtt = float(retry_resp.get("rtt_ms", 200.0))
        is_still_challenge = self.is_challenge_response(
            retry_status, retry_resp.get("headers") or {}, str(retry_resp.get("body", ""))
        )
        if (
            self.proxy_rotator is not None
            and new_lease.proxy_url is not None
            and not is_still_challenge
        ):
            self.proxy_rotator.report_success(new_lease.proxy_url, latency_ms=retry_rtt)

        promotion_cleared = (retry_status == 200 and not is_still_challenge)
        if promotion_cleared and not new_lease.is_expired():
            new_lease.reuse_count += 1
            self.stats["promoted_http_reuses"] += 1
        elif not promotion_cleared:
            async with dom_lock:
                if self.get_valid_lease(url) is new_lease:
                    self.invalidate_lease(url)
        return {
            **retry_resp,
            "execution_tier": "HTTP_PROMOTED_AFTER_BROWSER_SOLVE" if promotion_cleared else "CHALLENGE_NOT_CLEARED",
            "clearance_reused": promotion_cleared,
            "tls_impersonate": promoted_tls,
            "clearance_cookies": dict(new_lease.cookies),
            "challenge_cleared": promotion_cleared,
        }
