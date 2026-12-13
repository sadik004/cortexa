from __future__ import annotations





from dataclasses import dataclass

import hashlib

import heapq

import json

from typing import Any, Dict, List, Literal, Optional, Set

from urllib.parse import urlparse





ErrorCategory = Literal["NONE", "TRANSIENT_NETWORK", "RATE_LIMIT_429", "WAF_CHALLENGE", "SCHEMA_DRIFT", "FATAL_CONFIG"]





@dataclass

class QueuedTaskItem:

    priority: int

    seq: int

    task_id: str

    url: str

    domain: str

    payload: Dict[str, Any]





class SystemicErrorTaxonomy:

    """Classifies HTTP status codes and runtime exceptions into actionable systemic recovery categories."""





    def __init__(self) -> None:

        self._ready = True





    @staticmethod

    def classify_error(status_code: int = 0, error_message: str = "") -> ErrorCategory:

        # [AI_SLOT_START: CLASSIFY_SYSTEMIC_ERROR_TAXONOMY]

        msg_low = (error_message or "").lower()

        if 200 <= status_code < 400 and not any(k in msg_low for k in ("validation", "schema", "selector")):

            return "NONE"

        if status_code == 429 or "rate limit" in msg_low or "too many requests" in msg_low:

            return "RATE_LIMIT_429"

        if status_code in (401, 403) or any(k in msg_low for k in ("turnstile", "datadome", "captcha", "cloudflare")):

            return "WAF_CHALLENGE"

        if status_code in (500, 502, 503, 504) or any(k in msg_low for k in ("timeout", "reset", "eof", "connection")):

            return "TRANSIENT_NETWORK"

        if "validation" in msg_low or "schema" in msg_low or "selector" in msg_low:

            return "SCHEMA_DRIFT"

        return "FATAL_CONFIG"

        # [AI_SLOT_END: CLASSIFY_SYSTEMIC_ERROR_TAXONOMY]





class DomainSessionAffinityRouter:

    """Routes domain requests deterministically to sticky worker/session nodes using SHA-256 ring hashing."""





    def __init__(self, worker_nodes: List[str] | None = None) -> None:

        self.worker_nodes = list(worker_nodes or ["worker-01", "worker-02", "worker-03", "worker-04"])

        self._overrides: Dict[str, str] = {}





    def resolve_worker_for_url(self, url: str) -> str:

        # [AI_SLOT_START: RESOLVE_DOMAIN_AFFINITY_WORKER]

        domain = (urlparse(url).netloc or url).lower().strip()

        if domain in self._overrides:

            return self._overrides[domain]

        chosen = max(
            self.worker_nodes,
            key=lambda node: hashlib.sha256(f"{domain}:{node}".encode("utf-8")).digest(),
        )

        self._overrides[domain] = chosen

        return chosen

        # [AI_SLOT_END: RESOLVE_DOMAIN_AFFINITY_WORKER]





class DistributedIdempotencyQueue:

    """Priority task queue with cryptographic SHA-256 idempotency deduplication and crash recovery."""





    def __init__(self) -> None:

        self._heap: List[tuple[int, int, QueuedTaskItem]] = []

        self._seen_keys: Set[str] = set()

        self._seq = 0

        self.affinity = DomainSessionAffinityRouter()

        self.taxonomy = SystemicErrorTaxonomy()





    def enqueue(self, url: str, payload: Optional[Dict[str, Any]] = None, priority: int = 5) -> Optional[QueuedTaskItem]:

        # [AI_SLOT_START: IDEMPOTENT_PRIORITY_ENQUEUE]

        body = payload or {}

        def _norm_key_items(obj: Any) -> Any:
            if isinstance(obj, dict):
                return [(str(k), _norm_key_items(v)) for k, v in sorted(obj.items(), key=lambda kv: str(kv[0]))]
            if isinstance(obj, (list, tuple)):
                return [_norm_key_items(x) for x in obj]
            return obj

        raw_key = f"{url.strip()}|{json.dumps(_norm_key_items(body), default=str, separators=(',', ':'))}"

        task_id = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:16]

        if task_id in self._seen_keys:

            return None

        self._seen_keys.add(task_id)

        self._seq += 1

        domain = (urlparse(url).netloc or url).lower()

        item = QueuedTaskItem(

            priority=int(priority),

            seq=self._seq,

            task_id=task_id,

            url=url,

            domain=domain,

            payload=body,

        )

        heapq.heappush(self._heap, (item.priority, item.seq, item))

        return item

        # [AI_SLOT_END: IDEMPOTENT_PRIORITY_ENQUEUE]





    def dequeue(self) -> Optional[QueuedTaskItem]:

        if not self._heap:

            return None

        return heapq.heappop(self._heap)[2]





    def build_recovery_plan(self, status_code: int, error_message: str, current_worker: str) -> Dict[str, Any]:

        # [AI_SLOT_START: BUILD_AUTOMATED_RECOVERY_PLAN]

        category = self.taxonomy.classify_error(status_code=status_code, error_message=error_message)

        if category == "NONE":

            strategy = "NO_ACTION_REQUIRED"

        elif category == "RATE_LIMIT_429":

            strategy = "ROTATE_PROXY_AND_EXPONENTIAL_BACKOFF"

        elif category == "WAF_CHALLENGE":

            strategy = "ESCALATE_TIER3_BROWSER_AND_WARM_COOKIES"

        elif category == "TRANSIENT_NETWORK":

            strategy = "RETRY_IDEMPOTENT_ON_SAME_WORKER"

        elif category == "SCHEMA_DRIFT":

            strategy = "TRIGGER_4TIER_SELF_HEALING_RESOLVER"

        else:

            strategy = "HALT_AND_QUARANTINE_TASK"

        return {

            "recovered": category != "FATAL_CONFIG",

            "category": category,

            "strategy": strategy,

            "worker": current_worker,

        }

        # [AI_SLOT_END: BUILD_AUTOMATED_RECOVERY_PLAN]
