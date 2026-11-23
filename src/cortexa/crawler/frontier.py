"""Craw4LLM (arXiv:2502.13347) Best-First Priority Frontier & AIMD Host Politeness Controller."""
from __future__ import annotations

from dataclasses import dataclass, field
import heapq
import re
import time
from typing import Any, Dict, List, Optional, Set
from urllib.parse import urlparse

from cortexa.crawler.dedup import canonicalize_url

_TRAP_PATTERNS = (
    "/login",
    "/logout",
    "/signin",
    "/signup",
    "/register",
    "/cart",
    "/checkout",
    "/wp-admin",
    "/wp-login",
    "/calendar/",
    "replytocom=",
    "share=",
)

_HIGH_VALUE_SEGMENTS = (
    "/product",
    "/item",
    "/dp/",
    "/pricing",
    "/docs",
    "/api",
    "/article",
    "/research",
    "/catalog",
    "/store",
)


@dataclass(order=True)
class FrontierItem:
    sort_key: float
    seq: int
    url: str = field(compare=False)
    depth: int = field(compare=False, default=0)
    priority_score: float = field(compare=False, default=1.0)
    anchor_text: str = field(compare=False, default="")
    parent_url: Optional[str] = field(compare=False, default=None)
    discovered_at: float = field(compare=False, default_factory=time.time)
    metadata: Dict[str, Any] = field(compare=False, default_factory=dict)


class PriorityCrawlFrontier:
    """Max-priority crawl queue powered by Craw4LLM (arXiv:2502.13347) influence scoring."""

    def __init__(self, target_query: Optional[str] = None, max_depth: int = 4) -> None:
        self.target_query = target_query or ""
        self.query_tokens = re.findall(r"[a-z0-9]+", self.target_query.lower())
        self.max_depth = int(max_depth)
        self._heap: List[FrontierItem] = []
        self._seen: Set[str] = set()
        self._seq = 0

    def score_url(
        self,
        url: str,
        anchor_text: str = "",
        depth: int = 0,
        parent_score: float = 1.0,
    ) -> float:
        # [AI_SLOT_START: SCORE_CRAW4LLM_FRONTIER_URL]
        url_l = (url or "").lower()
        anchor_l = (anchor_text or "").lower()
        score = 1.0 + (0.25 * float(parent_score)) - (0.20 * int(depth))
        for seg in _HIGH_VALUE_SEGMENTS:
            if seg in url_l:
                score += 1.2
        for tok in self.query_tokens:
            if tok in url_l:
                score += 2.0
            if tok in anchor_l:
                score += 1.5
        return round(max(0.05, score), 4)
        # [AI_SLOT_END: SCORE_CRAW4LLM_FRONTIER_URL]

    def push(
        self,
        url: str,
        base_url: Optional[str] = None,
        anchor_text: str = "",
        depth: int = 0,
        parent_score: float = 1.0,
        parent_url: Optional[str] = None,
    ) -> bool:
        if int(depth) > self.max_depth:
            return False
        canon = canonicalize_url(url, base_url=base_url)
        if not canon or canon in self._seen:
            return False
        canon_l = canon.lower()
        if any(trap in canon_l for trap in _TRAP_PATTERNS):
            return False

        self._seen.add(canon)
        self._seq += 1
        prio = self.score_url(canon, anchor_text=anchor_text, depth=depth, parent_score=parent_score)
        heapq.heappush(
            self._heap,
            FrontierItem(
                sort_key=-prio,
                seq=self._seq,
                url=canon,
                depth=int(depth),
                priority_score=prio,
                anchor_text=anchor_text,
                parent_url=parent_url,
            ),
        )
        return True

    def pop(self) -> Optional[FrontierItem]:
        return heapq.heappop(self._heap) if self._heap else None

    def __len__(self) -> int:
        return len(self._heap)


@dataclass
class HostPolitenessState:
    host: str
    ewma_rtt_ms: float = 150.0
    current_delay_ms: float = 100.0
    concurrency_limit: int = 4
    consecutive_ok: int = 0


class HostPolitenessController:
    """Host-Aware AIMD Politeness Controller (arXiv:2610.13321)."""

    def __init__(self, min_delay_ms: float = 50.0, max_delay_ms: float = 10000.0) -> None:
        self.min_delay_ms = float(min_delay_ms)
        self.max_delay_ms = float(max_delay_ms)
        self._hosts: Dict[str, HostPolitenessState] = {}

    @staticmethod
    def _extract_host(url_or_host: str) -> str:
        if "://" in url_or_host:
            return (urlparse(url_or_host).hostname or url_or_host).lower()
        return url_or_host.lower().strip()

    def record_observation(
        self,
        url_or_host: str,
        status_code: int,
        rtt_ms: float,
        retry_after_header: Optional[str] = None,
    ) -> HostPolitenessState:
        # [AI_SLOT_START: UPDATE_HOST_AIMD_POLITENESS]
        host = self._extract_host(url_or_host)
        st = self._hosts.setdefault(host, HostPolitenessState(host=host))
        st.ewma_rtt_ms = round(0.7 * st.ewma_rtt_ms + 0.3 * max(1.0, float(rtt_ms)), 2)

        if int(status_code) in (429, 503, 403):
            st.consecutive_ok = 0
            st.concurrency_limit = max(1, st.concurrency_limit // 2)
            ra_ms = 0.0
            if retry_after_header and str(retry_after_header).strip().isdigit():
                ra_ms = float(retry_after_header) * 1000.0
            st.current_delay_ms = round(min(self.max_delay_ms, max(st.current_delay_ms * 2.0, ra_ms, st.ewma_rtt_ms * 2.0)), 2)
        else:
            st.consecutive_ok += 1
            if st.consecutive_ok >= 3:
                st.concurrency_limit = min(8, st.concurrency_limit + 1)
            target = max(self.min_delay_ms, st.ewma_rtt_ms * 0.5, st.current_delay_ms * 0.9)
            st.current_delay_ms = round(min(self.max_delay_ms, target), 2)
        return st
        # [AI_SLOT_END: UPDATE_HOST_AIMD_POLITENESS]

