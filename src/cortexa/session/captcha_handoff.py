"""Challenge Infinite-Loop Circuit Breaker & Human-in-the-Loop Session Handoff Manager."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import time
from typing import Any, Dict, Optional


@dataclass
class HandoffTicket:
    ticket_id: str
    url: str
    reason: str
    trust_score: float
    challenge_count: int
    handoff_status: str = "PENDING_HUMAN_OPERATOR"
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class CaptchaLoopAndHandoffManager:
    """Detects infinite challenge loops, triggers identity rotation, and emits human handoff tickets."""

    def __init__(self, max_challenges: int = 3) -> None:
        if max_challenges < 1:
            raise ValueError("max_challenges must be >= 1")
        self.max_challenges = int(max_challenges)
        self.challenge_count = 0
        self.circuit_state = "CLOSED"
        self.trust_score = 1.0
        self._ticket_seq = 0

    def record_navigation(self, url: str, is_challenge: bool = False) -> Dict[str, Any]:
        ticket_dict: Optional[Dict[str, Any]] = None
        if is_challenge:
            self.challenge_count += 1
            self.trust_score = max(0.0, round(self.trust_score - 0.30, 3))
            if self.challenge_count >= self.max_challenges:
                self.circuit_state = "OPEN"
                action = "ABORT_AND_HANDOFF"
                self._ticket_seq += 1
                ticket = HandoffTicket(
                    ticket_id=f"handoff_{self._ticket_seq}",
                    url=url,
                    reason="captcha_infinite_loop_detected",
                    trust_score=self.trust_score,
                    challenge_count=self.challenge_count,
                )
                ticket_dict = ticket.to_dict()
            else:
                self.circuit_state = "HALF_OPEN"
                action = "ROTATE_IDENTITY"
        else:
            self.challenge_count = max(0, self.challenge_count - 1)
            self.trust_score = min(1.0, round(self.trust_score + 0.05, 3))
            self.circuit_state = "CLOSED"
            action = "PROCEED"

        return {
            "url": url,
            "circuit_state": self.circuit_state,
            "challenge_count": self.challenge_count,
            "trust_score": self.trust_score,
            "recommended_action": action,
            "handoff_ticket": ticket_dict,
        }

