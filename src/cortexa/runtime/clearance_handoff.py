"""Browser-to-HTTP Clearance Lease Promotion Bridge & Human-in-the-Loop Escalation Ticket Manager."""
from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Dict, Optional, Tuple
from urllib.parse import urlparse
import uuid

from cortexa.contracts.clearance import ClearanceLease


def _normalize_domain(url_or_domain: str) -> str:
    if "://" in url_or_domain:
        host = urlparse(url_or_domain).hostname or url_or_domain
    else:
        host = url_or_domain.split("/")[0].split(":")[0]
    return host.strip().lower()


@dataclass
class HandoffTicket:
    ticket_id: str
    url: str
    domain: str
    reason: str
    status: str = "PENDING_HUMAN_OPERATOR"
    created_at: float = field(default_factory=time.time)
    resolved_at: Optional[float] = None


class ClearanceHandoffBridge:
    """Promotes solved browser clearance cookies to fast HTTP sessions and manages human handoff tickets."""

    def __init__(self) -> None:
        self._leases: Dict[str, ClearanceLease] = {}
        self._tickets: Dict[str, HandoffTicket] = {}

    def promote_verified_lease(
        self,
        url_or_domain: str,
        cookies: Dict[str, str],
        user_agent: str,
        status_code: int = 200,
        is_challenge: bool = False,
        proxy_url: Optional[str] = None,
        ttl_seconds: float = 1800.0,
        now: Optional[float] = None,
    ) -> Tuple[str, Optional[ClearanceLease]]:
        """Pre-promotion check: only verified 200 non-challenge captures get leased for HTTP promotion."""
        if int(status_code) != 200 or bool(is_challenge):
            return "CHALLENGE_NOT_CLEARED", None
        lease = self.promote_lease(
            url_or_domain=url_or_domain,
            cookies=cookies,
            user_agent=user_agent,
            proxy_url=proxy_url,
            ttl_seconds=ttl_seconds,
            now=now,
        )
        return "LEASE_PROMOTED", lease

    def promote_lease(
        self,
        url_or_domain: str,
        cookies: Dict[str, str],
        user_agent: str,
        proxy_url: Optional[str] = None,
        ttl_seconds: float = 1800.0,
        now: Optional[float] = None,
        status_code: Optional[int] = None,
        is_challenge: bool = False,
    ) -> Optional[ClearanceLease]:
        if (status_code is not None and int(status_code) != 200) or bool(is_challenge):
            return None
        dom = _normalize_domain(url_or_domain)
        lease = ClearanceLease(
            domain=dom,
            cookies=dict(cookies),
            user_agent=user_agent,
            proxy_url=proxy_url,
            acquired_at=time.time() if now is None else float(now),
            ttl_seconds=float(ttl_seconds),
        )
        self._leases[dom] = lease
        return lease

    def get_valid_lease(
        self, url_or_domain: str, now: Optional[float] = None
    ) -> Optional[ClearanceLease]:
        dom = _normalize_domain(url_or_domain)
        lease = self._leases.get(dom)
        if lease is None:
            return None
        if lease.is_expired(now=now):
            del self._leases[dom]
            return None
        lease.reuse_count += 1
        return lease

    def invalidate_lease(self, url_or_domain: str) -> None:
        dom = _normalize_domain(url_or_domain)
        self._leases.pop(dom, None)

    def create_handoff_ticket(
        self, url: str, reason: str = "unsolvable_challenge"
    ) -> HandoffTicket:
        tid = f"handoff_{uuid.uuid4().hex[:12]}"
        ticket = HandoffTicket(
            ticket_id=tid,
            url=url,
            domain=_normalize_domain(url),
            reason=reason,
        )
        self._tickets[tid] = ticket
        return ticket

    def resolve_handoff_ticket(
        self,
        ticket_id: str,
        solved_cookies: Dict[str, str],
        user_agent: str,
        proxy_url: Optional[str] = None,
        now: Optional[float] = None,
    ) -> ClearanceLease:
        if ticket_id not in self._tickets:
            raise KeyError(f"Unknown handoff ticket: {ticket_id}")
        ticket = self._tickets[ticket_id]
        ts = time.time() if now is None else float(now)
        ticket.status = "RESOLVED"
        ticket.resolved_at = ts
        return self.promote_lease(
            url_or_domain=ticket.domain,
            cookies=solved_cookies,
            user_agent=user_agent,
            proxy_url=proxy_url,
            now=ts,
        )

