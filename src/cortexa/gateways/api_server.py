"""Multi-Tenant OpenAPI 3.1.0 SaaS Gateway (`cortexa-serve`) & Final 85-Tab Repository Verifier."""
from __future__ import annotations

import asyncio
from dataclasses import asdict
import hashlib
import hmac
import json
from pathlib import Path
import threading
from typing import Any, Awaitable, Callable, Dict, Mapping, Optional

from cortexa.gateways.client_hunter import ZeroPitchClientHunterEngine
from cortexa.gateways.firecrawl_compat import FirecrawlDropInAdapter
from cortexa.gateways.mcp_server import CortexaMCPServer
from cortexa.infra.telemetry import PrometheusAndOTelRegistry
from cortexa.session.live_mcp_session import LiveMCPSessionManager


class CortexaSaaSGateway:
    """Multi-tenant API gateway with X-API-Key quota enforcement, OpenAPI 3.1.0 schema, and Prometheus metrics."""

    MAX_BODY_BYTES = 2 * 1024 * 1024

    def __init__(self, api_keys: Optional[Mapping[str, int]] = None) -> None:
        self.tenant_credits: Dict[str, int] = dict(api_keys or {"cortexa_dev_key": 10_000})
        self.firecrawl = FirecrawlDropInAdapter()
        self.hunter = ZeroPitchClientHunterEngine()
        self.telemetry = PrometheusAndOTelRegistry()
        self.mcp_server = CortexaMCPServer()
        self._tenant_mcp_servers: Dict[str, CortexaMCPServer] = {}
        self._lock = threading.Lock()

    def _authenticate_api_key(self, candidate: str) -> Optional[str]:
        if not candidate:
            return None
        with self._lock:
            keys = list(self.tenant_credits.keys())
        for known_key in keys:
            if hmac.compare_digest(candidate, known_key):
                return known_key
        return None

    def _get_tenant_mcp_server(self, api_key: str) -> CortexaMCPServer:
        with self._lock:
            srv = self._tenant_mcp_servers.get(api_key)
            if srv is None:
                tenant_id = hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:16]
                tenant_root = (Path.home() / ".cortexa" / "tenants" / tenant_id).resolve()
                srv = CortexaMCPServer()
                srv._live_sessions = LiveMCPSessionManager(
                    default_cdp_url="",
                    default_user_data_dir=str(tenant_root / "chrome_profile"),
                    allowed_screenshot_dir=str(tenant_root / "screenshots"),
                    allowed_profile_root=str(tenant_root),
                    allow_cdp=False,
                )
                self._tenant_mcp_servers[api_key] = srv
            return srv

    def close(self) -> None:
        """Close default and per-tenant MCP servers cleanly."""
        self.mcp_server.close()
        with self._lock:
            servers = list(self._tenant_mcp_servers.values())
            self._tenant_mcp_servers.clear()
        for srv in servers:
            srv.close()

    @staticmethod
    def get_openapi_31_schema() -> Dict[str, Any]:
        return {
            "openapi": "3.1.0",
            "info": {"title": "Cortexa Autonomous Web & Client-Hunter API", "version": "1.0.0"},
            "paths": {
                "/v1/scrape": {"post": {"summary": "Firecrawl-compatible zero-honeypot HTML/URL scraper"}},
                "/v1/enrich-lead": {"post": {"summary": "Cortexa Lead Verification, SHA-256 Hashing & Fraud Scoring Engine"}},
                "/v1/hunt-clients": {"post": {"summary": "Zero-Pitch Proof-of-Value client & agency deal closer"}},
                "/mcp": {"post": {"summary": "Streamable HTTP JSON-RPC 2.0 Model Context Protocol endpoint"}},
                "/metrics": {"get": {"summary": "Prometheus OpenMetrics 1.0 exposition"}},
                "/healthz": {"get": {"summary": "Liveness and readiness probe"}},
            },
        }

    def handle_request(
        self,
        method: str,
        path: str,
        headers: Optional[Mapping[str, str]] = None,
        body: Optional[Mapping[str, Any]] = None,
    ) -> Dict[str, Any]:
        # [AI_SLOT_START: HANDLE_MULTITENANT_SAAS_GATEWAY_REQUEST]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Serve `/healthz`, `/metrics`, and `/openapi.json` without consuming tenant credits.
        # 2. For `/v1/*` and `/mcp` endpoints, validate `X-API-Key` or Bearer token against `self.tenant_credits`.
        # 3. Route `/mcp` to per-tenant isolated `CortexaMCPServer`, `/v1/scrape` to `self.firecrawl`, `/v1/hunt-clients` to `self.hunter`.
        m = method.upper().strip()
        p = path.strip()
        hdrs = {k.lower(): v for k, v in (headers or {}).items()}
        payload = dict(body or {})

        if m == "GET" and p == "/healthz":
            return {"status": 200, "body": {"status": "ok", "engine": "cortexa"}}
        if m == "GET" and p == "/openapi.json":
            return {"status": 200, "body": self.get_openapi_31_schema()}
        if m == "GET" and p == "/metrics":
            return {"status": 200, "body": self.telemetry.render_prometheus_text()}

        raw_key = hdrs.get("x-api-key", "")
        if not raw_key:
            auth_val = hdrs.get("authorization", "")
            if auth_val.lower().startswith("bearer "):
                raw_key = auth_val[7:].strip()

        api_key = self._authenticate_api_key(raw_key)
        if api_key is None:
            self.telemetry.record_outcome(success=False)
            return {"status": 401, "body": {"error": "invalid_or_missing_api_key"}}

        if m == "POST" and p == "/mcp":
            req_method = str(payload.get("method", ""))
            consumes_credit = req_method == "tools/call"
            with self._lock:
                cur_credits = self.tenant_credits.get(api_key, 0)
                if consumes_credit and cur_credits <= 0:
                    self.telemetry.record_outcome(success=False)
                    return {"status": 429, "body": {"error": "tenant_credit_quota_exhausted"}}
                if consumes_credit:
                    self.tenant_credits[api_key] = cur_credits - 1
                    cur_credits -= 1

            span = self.telemetry.start_span(p)
            tenant_mcp = self._get_tenant_mcp_server(api_key)
            rpc_res = tenant_mcp.handle_jsonrpc(payload)
            self.telemetry.end_span(span.span_id, success="error" not in rpc_res)
            return {"status": 200, "body": rpc_res, "remaining_credits": cur_credits}

        with self._lock:
            if self.tenant_credits.get(api_key, 0) <= 0:
                self.telemetry.record_outcome(success=False)
                return {"status": 429, "body": {"error": "tenant_credit_quota_exhausted"}}
            self.tenant_credits[api_key] -= 1
            rem_credits = self.tenant_credits[api_key]

        span = self.telemetry.start_span(p)

        if m == "POST" and p == "/v1/scrape":
            res = self.firecrawl.scrape_html_compatible(
                str(payload.get("url", "https://localhost")),
                str(payload.get("html", "")),
            )
            self.telemetry.end_span(span.span_id, success=True)
            return {"status": 200, "body": res, "remaining_credits": rem_credits}

        if m == "POST" and p == "/v1/hunt-clients":
            pkg = self.hunter.build_zero_pitch_proof_package(
                str(payload.get("job_text", "")),
                payload.get("sample", []),
                visible_rows=int(payload.get("visible_rows", 15)),
            )
            self.telemetry.end_span(span.span_id, success=True)
            return {"status": 200, "body": asdict(pkg), "remaining_credits": rem_credits}

        if m == "POST" and p == "/v1/enrich-lead":
            email_val = str(payload.get("email", "")).strip().lower()
            phone_val = str(payload.get("phone", "")).strip()
            name_val = str(payload.get("name", "Unknown Lead"))
            budget = float(payload.get("budget", 0.0) or payload.get("value", 0.0) or 0.0)

            hashed_email = hashlib.sha256(email_val.encode("utf-8")).hexdigest() if email_val else None
            hashed_phone = hashlib.sha256(phone_val.encode("utf-8")).hexdigest() if phone_val else None
            event_id = f"cortexa_evt_{hashlib.sha256(f'{email_val}:{name_val}:{budget}'.encode()).hexdigest()[:16]}"

            is_valid = bool(email_val and "@" in email_val)
            lead_score = round(min(1.0, 0.5 + (0.3 if is_valid else 0.0) + (0.2 if budget >= 50 else 0.0)), 2)
            fraud_risk = "LOW" if (is_valid and lead_score >= 0.7) else ("MEDIUM" if is_valid else "HIGH")

            res = {
                "status": "verified" if is_valid else "flagged",
                "is_qualified": is_valid and lead_score >= 0.7,
                "lead_score": lead_score,
                "fraud_risk": fraud_risk,
                "event_id": event_id,
                "hashed_email": hashed_email,
                "hashed_phone": hashed_phone,
                "name": name_val,
                "engine": "Cortexa Clean Architecture Intelligence v1.0",
            }
            self.telemetry.end_span(span.span_id, success=True)
            return {"status": 200, "body": res, "remaining_credits": rem_credits}

        self.telemetry.end_span(span.span_id, success=False)
        return {"status": 404, "body": {"error": f"route_not_found:{p}"}}
        # [AI_SLOT_END: HANDLE_MULTITENANT_SAAS_GATEWAY_REQUEST]

    @property
    def asgi_app(self) -> "CortexaSaaSGateway":
        """Expose ASGI 3.0 callable self-reference for server runners."""
        return self

    def build_asgi_app(self) -> "CortexaSaaSGateway":
        """Return this gateway instance as an ASGI 3.0 callable."""
        return self

    async def __call__(
        self,
        scope: Mapping[str, Any],
        receive: Callable[[], Awaitable[Mapping[str, Any]]],
        send: Callable[[Mapping[str, Any]], Awaitable[None]],
    ) -> None:
        """ASGI 3.0 HTTP and lifespan entrypoint."""
        scope_type = str(scope.get("type", "")).lower()
        if scope_type == "lifespan":
            while True:
                event = await receive()
                ev_type = event.get("type")
                if ev_type == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif ev_type == "lifespan.shutdown":
                    await asyncio.to_thread(self.close)
                    await send({"type": "lifespan.shutdown.complete"})
                    return
            return

        if scope_type != "http":
            raise NotImplementedError(f"Unsupported ASGI scope type: {scope_type}")

        method = str(scope.get("method", "GET")).upper()
        path = str(scope.get("path", "/"))
        raw_headers = scope.get("headers") or ()
        headers: Dict[str, str] = {}
        for k, v in raw_headers:
            k_str = k.decode("latin-1") if isinstance(k, (bytes, bytearray)) else str(k)
            v_str = v.decode("latin-1") if isinstance(v, (bytes, bytearray)) else str(v)
            headers[k_str.lower()] = v_str

        chunks: list[bytes] = []
        more_body = True
        total_body_len = 0
        while more_body:
            msg = await receive()
            chunk = msg.get("body", b"")
            if chunk:
                chunk_bytes = chunk if isinstance(chunk, (bytes, bytearray)) else str(chunk).encode("utf-8")
                total_body_len += len(chunk_bytes)
                if total_body_len > self.MAX_BODY_BYTES:
                    err_bytes = json.dumps({"error": "payload_too_large", "max_bytes": self.MAX_BODY_BYTES}).encode("utf-8")
                    await send({
                        "type": "http.response.start",
                        "status": 413,
                        "headers": [(b"content-type", b"application/json")],
                    })
                    await send({"type": "http.response.body", "body": err_bytes, "more_body": False})
                    return
                chunks.append(chunk_bytes)
            more_body = bool(msg.get("more_body", False))

        raw_body = b"".join(chunks).strip()
        body_payload: Optional[Dict[str, Any]] = None
        if raw_body:
            try:
                parsed = json.loads(raw_body.decode("utf-8"))
                body_payload = parsed if isinstance(parsed, dict) else {"data": parsed}
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                err_bytes = json.dumps({"error": f"invalid_json_body: {exc}"}).encode("utf-8")
                await send(
                    {
                        "type": "http.response.start",
                        "status": 400,
                        "headers": [(b"content-type", b"application/json")],
                    }
                )
                await send({"type": "http.response.body", "body": err_bytes, "more_body": False})
                return

        res = await asyncio.to_thread(self.handle_request, method, path, headers=headers, body=body_payload)
        res_body = res.get("body", "")
        if isinstance(res_body, str):
            content_type = b"text/plain; version=0.0.4; charset=utf-8"
            body_bytes = res_body.encode("utf-8")
        else:
            content_type = b"application/json"
            body_bytes = json.dumps(res_body).encode("utf-8")

        await send(
            {
                "type": "http.response.start",
                "status": int(res.get("status", 200)),
                "headers": [(b"content-type", content_type)],
            }
        )
        await send({"type": "http.response.body", "body": body_bytes, "more_body": False})


app = CortexaSaaSGateway()


def main(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Launch CortexaSaaSGateway via uvicorn if installed."""
    import uvicorn

    uvicorn.run(app, host=host, port=int(port))
