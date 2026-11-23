# File: E:\Cortexa\src\cortexa\contracts\clearance.py
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, Optional


@dataclass
class ClearanceLease:
    """Unified L0 Browser-to-HTTP clearance lease across vault, handoff, and transport bridge."""

    domain: str
    cookies: Dict[str, str] = field(default_factory=dict)
    user_agent: str = ""
    headers: Dict[str, str] = field(default_factory=dict)
    sec_ch_ua: str = '"Chromium";v="131", "Not_A Brand";v="24"'
    proxy_url: Optional[str] = None
    ja4_profile: str = "chrome131"
    tls_impersonate: str = "chrome131"
    created_at: Optional[float] = None
    acquired_at: Optional[float] = None
    ttl_seconds: float = 1800.0
    reuse_count: int = 0

    def __post_init__(self) -> None:
        if self.acquired_at is None and self.created_at is None:
            now = time.time()
            self.created_at = now
            self.acquired_at = now
        elif self.acquired_at is None and self.created_at is not None:
            self.acquired_at = float(self.created_at)
        elif self.created_at is None and self.acquired_at is not None:
            self.created_at = float(self.acquired_at)
        if not self.user_agent and "User-Agent" in self.headers:
            self.user_agent = str(self.headers["User-Agent"])

    @property
    def expires_at(self) -> float:
        base = float(self.created_at if self.created_at is not None else (self.acquired_at or 0.0))
        return base + float(self.ttl_seconds)

    def is_expired(self, now: Optional[float] = None) -> bool:
        curr = time.time() if now is None else float(now)
        base = float(self.acquired_at if self.acquired_at is not None else (self.created_at or 0.0))
        return (curr - base) >= float(self.ttl_seconds)

    def is_valid(self, current_time: Optional[float] = None, proxy_url: Optional[str] = "direct") -> bool:
        now = time.time() if current_time is None else float(current_time)
        lease_proxy = self.proxy_url if self.proxy_url is not None else "direct"
        target_proxy = proxy_url if proxy_url is not None else "direct"
        return (now < self.expires_at) and ((lease_proxy or "direct") == (target_proxy or "direct")) and bool(self.cookies)

    def to_request_headers(self, extra_headers: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        cookie_str = "; ".join(f"{k}={v}" for k, v in sorted(self.cookies.items()))
        hdrs = dict(self.headers)
        if self.user_agent:
            hdrs.setdefault("User-Agent", self.user_agent)
        if cookie_str:
            hdrs["Cookie"] = cookie_str
        if extra_headers:
            hdrs.update(extra_headers)
        return hdrs

    def to_http_headers(self) -> Dict[str, str]:
        cookie_str = "; ".join(f"{k}={v}" for k, v in sorted(self.cookies.items()))
        return {
            "User-Agent": self.user_agent,
            "Sec-CH-UA": self.sec_ch_ua,
            "Cookie": cookie_str,
        }

    def to_cookie_header(self) -> str:
        return "; ".join(f"{k}={v}" for k, v in self.cookies.items())

    def build_request_headers(self, extra_headers: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        merged = dict(self.headers)
        if self.user_agent and "User-Agent" not in merged:
            merged["User-Agent"] = self.user_agent
        cookie_str = self.to_cookie_header()
        if cookie_str:
            merged["Cookie"] = cookie_str
        if extra_headers:
            merged.update(extra_headers)
        return merged
