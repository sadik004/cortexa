from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Dict, List, Optional


@dataclass
class PooledClearanceToken:
    token_id: str
    domain: str
    cookies: Dict[str, str]
    user_agent: str
    proxy_url: str
    ja4_profile: str = "chrome_131_win11"
    created_at: float = field(default_factory=time.time)
    ttl_seconds: float = 1800.0
    use_count: int = 0
    burn_strikes: int = 0
    status_code: int = 200
    is_challenge: bool = False

    def is_expired(self, now: float) -> bool:
        return (now - self.created_at) >= self.ttl_seconds

    @property
    def is_verified(self) -> bool:
        return int(self.status_code) == 200 and not bool(self.is_challenge)


class ClearanceTokenPool:
    """Maintains a multi-slot pool of pre-solved clearance tokens bound to sticky proxies and User-Agents."""

    def __init__(self, max_strikes: int = 2) -> None:
        self.max_strikes = max(1, int(max_strikes))
        self._pools: Dict[str, List[PooledClearanceToken]] = {}

    def add_token(self, token: PooledClearanceToken) -> bool:
        if not token.is_verified:
            return False
        dom = token.domain.strip().lower()
        bucket = self._pools.setdefault(dom, [])
        bucket.append(token)
        return True

    def acquire_token(
        self, domain: str, now: Optional[float] = None
    ) -> Optional[PooledClearanceToken]:
        curr = time.time() if now is None else float(now)
        dom = domain.strip().lower()
        bucket = self._pools.get(dom, [])
        valid = [
            t
            for t in bucket
            if not t.is_expired(curr)
            and t.burn_strikes < self.max_strikes
            and t.is_verified
        ]
        self._pools[dom] = valid
        if not valid:
            return None
        valid.sort(key=lambda t: (t.use_count, t.created_at))
        chosen = valid[0]
        chosen.use_count += 1
        return chosen

    def report_feedback(self, domain: str, token_id: str, challenged: bool) -> None:
        dom = domain.strip().lower()
        bucket = self._pools.get(dom, [])
        remaining: List[PooledClearanceToken] = []
        for tok in bucket:
            if tok.token_id == token_id and challenged:
                tok.burn_strikes += 1
            if tok.burn_strikes < self.max_strikes:
                remaining.append(tok)
        self._pools[dom] = remaining
