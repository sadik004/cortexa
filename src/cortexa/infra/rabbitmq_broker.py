"""RabbitMQ AMQP 0-9-1 Priority Task Broker with Consumer Ack/Nack & Dead-Letter Exchange (DLX)."""
from __future__ import annotations

from dataclasses import dataclass, field
import heapq
import time
from typing import Any, Dict, List, Optional
import uuid


@dataclass(order=True)
class AMQPEnvelope:
    sort_key: int
    seq: int
    delivery_tag: str = field(compare=False)
    routing_key: str = field(compare=False)
    payload: Dict[str, Any] = field(compare=False)
    priority: int = field(compare=False, default=5)
    delivery_attempts: int = field(compare=False, default=0)
    x_death_reason: Optional[str] = field(compare=False, default=None)
    published_at: float = field(compare=False, default_factory=time.time)


class AMQPTaskBrokerWithDLX:
    """AMQP 0-9-1 compliant priority task queue with publisher confirms, Ack/Nack tracking, and Dead-Letter Exchange."""

    def __init__(
        self,
        amqp_url: str = "amqp://guest:guest@127.0.0.1:5672/",
        max_retries: int = 3,
    ) -> None:
        self.amqp_url = amqp_url
        self.max_retries = max(0, int(max_retries))
        self._seq = 0
        self._queues: Dict[str, List[AMQPEnvelope]] = {}
        self._in_flight: Dict[str, AMQPEnvelope] = {}
        self.dead_letter_queue: List[AMQPEnvelope] = []

    def publish(self, routing_key: str, payload: Dict[str, Any], priority: int = 5) -> str:
        # [AI_SLOT_START: PUBLISH_AMQP_PRIORITY_MESSAGE]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Clamp `priority` to AMQP `[0, 9]` range and negate as `sort_key = -clamped_prio` for max-priority ordering.
        # 2. Push `AMQPEnvelope` into `self._queues[routing_key]` and return `delivery_tag`.
        clamped_p = max(0, min(9, int(priority)))
        self._seq += 1
        tag = f"dtag_{uuid.uuid4().hex[:12]}"
        env = AMQPEnvelope(
            sort_key=-clamped_p,
            seq=self._seq,
            delivery_tag=tag,
            routing_key=routing_key,
            payload=dict(payload),
            priority=clamped_p,
        )
        q = self._queues.setdefault(routing_key, [])
        heapq.heappush(q, env)
        return tag
        # [AI_SLOT_END: PUBLISH_AMQP_PRIORITY_MESSAGE]

    def consume_one(self, routing_key: str) -> Optional[AMQPEnvelope]:
        q = self._queues.get(routing_key, [])
        if not q:
            return None
        env = heapq.heappop(q)
        env.delivery_attempts += 1
        self._in_flight[env.delivery_tag] = env
        return env

    def ack(self, delivery_tag: str) -> bool:
        return self._in_flight.pop(delivery_tag, None) is not None

    def nack(self, delivery_tag: str, requeue: bool = True, reason: str = "worker_rejected") -> str:
        # [AI_SLOT_START: HANDLE_AMQP_NACK_AND_DLX_ROUTING]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Pop `delivery_tag` from `self._in_flight`. If missing, return `"NOT_FOUND"`.
        # 2. If `requeue=True` and `env.delivery_attempts <= self.max_retries`, push back onto `self._queues[env.routing_key]` and return `"REQUEUED"`.
        # 3. Otherwise set `env.x_death_reason` and append to `self.dead_letter_queue`, returning `"DEAD_LETTERED"`.
        env = self._in_flight.pop(delivery_tag, None)
        if env is None:
            return "NOT_FOUND"
        if requeue and env.delivery_attempts <= self.max_retries:
            self._seq += 1
            env.seq = self._seq
            heapq.heappush(self._queues.setdefault(env.routing_key, []), env)
            return "REQUEUED"
        env.x_death_reason = reason if not requeue else "max_retries_exceeded"
        self.dead_letter_queue.append(env)
        return "DEAD_LETTERED"
        # [AI_SLOT_END: HANDLE_AMQP_NACK_AND_DLX_ROUTING]

