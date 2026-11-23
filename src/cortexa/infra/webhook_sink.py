"""RFC 2104 HMAC-SHA256 Signed Webhook Sink for n8n, Make.com, GoHighLevel & HubSpot."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from typing import Any, Callable, Dict, List, Mapping, Optional
import urllib.error
import urllib.request

_logger = logging.getLogger(__name__)


class HMACSignedWebhookSink:
    """Signs and dispatches webhook payloads with RFC 2104 HMAC-SHA256 and Idempotency-Key headers."""

    def __init__(
        self,
        endpoint_url: str,
        signing_secret: str = "cortexa_default_secret",
        transport_sender: Optional[Callable[[str, str, Dict[str, str]], int]] = None,
        live_http: bool = False,
        timeout_sec: float = 10.0,
    ) -> None:
        self.endpoint_url = str(endpoint_url)
        self.signing_secret = str(signing_secret)
        self._sender = transport_sender
        self.live_http = bool(live_http)
        self.timeout_sec = float(timeout_sec)
        self.delivered_envelopes: List[Dict[str, Any]] = []
        self.warnings: List[str] = []

    def build_signed_envelope(
        self,
        payload: Mapping[str, Any],
        event_type: str = "cortexa.record.extracted",
        timestamp: Optional[int] = None,
    ) -> Dict[str, Any]:
        # [AI_SLOT_START: BUILD_RFC2104_HMAC_SIGNED_WEBHOOK_ENVELOPE]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Serialize `{"event": event_type, "data": dict(payload)}` canonically (excluding volatile timestamp) for `Idempotency-Key`.
        # 2. Compute `sig = hmac.new(secret, f"{ts}.{body}".encode(), hashlib.sha256).hexdigest()` over timestamped JSON body.
        # 3. Return `{"endpoint": self.endpoint_url, "body": body, "headers": {...}}`.
        ts = int(time.time()) if timestamp is None else int(timestamp)
        canonical_event_str = json.dumps(
            {"event": event_type, "data": dict(payload)},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )
        idem_key = hashlib.sha256(canonical_event_str.encode("utf-8")).hexdigest()[:24]

        body_obj = {"event": event_type, "timestamp": ts, "data": dict(payload)}
        body_str = json.dumps(body_obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
        signing_input = f"{ts}.{body_str}".encode("utf-8")
        digest = hmac.new(self.signing_secret.encode("utf-8"), signing_input, hashlib.sha256).hexdigest()

        headers = {
            "Content-Type": "application/json",
            "X-Cortexa-Event": event_type,
            "X-Cortexa-Timestamp": str(ts),
            "X-Cortexa-Signature-256": f"sha256={digest}",
            "Idempotency-Key": f"idem_{idem_key}",
        }
        return {"endpoint": self.endpoint_url, "body": body_str, "headers": headers}
        # [AI_SLOT_END: BUILD_RFC2104_HMAC_SIGNED_WEBHOOK_ENVELOPE]

    def verify_signature(
        self,
        body_str: str,
        timestamp_str: str,
        signature_header: str,
        *,
        max_age_sec: Optional[int] = 300,
        now_ts: Optional[int] = None,
    ) -> bool:
        try:
            ts_int = int(timestamp_str)
        except (TypeError, ValueError):
            return False
        if max_age_sec is not None:
            ref_now = int(time.time()) if now_ts is None else int(now_ts)
            if abs(ref_now - ts_int) > int(max_age_sec):
                return False
        expected = "sha256=" + hmac.new(
            self.signing_secret.encode("utf-8"),
            f"{timestamp_str}.{body_str}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, str(signature_header))

    def send(self, payload: Mapping[str, Any], event_type: str = "cortexa.record.extracted") -> Dict[str, Any]:
        env = self.build_signed_envelope(payload, event_type=event_type)
        if self._sender is not None:
            status_code = int(self._sender(self.endpoint_url, env["body"], env["headers"]))
            env["delivery_mode"] = "CUSTOM_TRANSPORT"
        elif self.live_http and self.endpoint_url.startswith(("http://", "https://")):
            req = urllib.request.Request(
                self.endpoint_url,
                data=env["body"].encode("utf-8"),
                headers=env["headers"],
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                    status_code = int(resp.getcode() or 200)
                env["delivery_mode"] = "LIVE_HTTP"
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                status_code = 503
                env["delivery_mode"] = "LIVE_HTTP_ERROR"
                msg = f"Webhook live HTTP delivery failed for {self.endpoint_url}: {exc}"
                self.warnings.append(msg)
                _logger.warning(msg)
        else:
            status_code = 200
            env["delivery_mode"] = "OFFLINE_SIMULATED"
        env["status_code"] = status_code
        self.delivered_envelopes.append(env)
        return env
