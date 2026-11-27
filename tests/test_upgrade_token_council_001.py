"""Zero-mock verification suite for UPGRADE-TOKEN-COUNCIL-001."""
from __future__ import annotations

import asyncio
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import inspect
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict, List

import pytest

from cortexa.brain.expert_council import (
    ExpertOpinion,
    GeminiAPIExpertProvider,
    LocalSkillsKnowledgeProvider,
    MultiExpertCouncil,
    _extract_key_points,
)
from cortexa.brain.live_funnel_auditor import LiveFunnelAuditResult
from cortexa.contracts.models import (
    AdsAuditSummary,
    CouncilVerdict,
    DeduplicationAuditReport,
    ExpertDomain,
    GoogleAdsEnhancedAuditReport,
    NavigationStep,
    TelemetryKind,
    TelemetryRecord,
)
from cortexa.cortexa_facade import Cortexa
from cortexa.gateways.mcp_server import CortexaMCPServer
from cortexa.session.live_mcp_session import LiveMCPSessionManager, LiveSession


def test_mcp_schema_profiles_and_dispatch_compat(monkeypatch: pytest.MonkeyPatch) -> None:
    srv = CortexaMCPServer()
    monkeypatch.delenv("CORTEXA_MCP_PROFILE", raising=False)
    core_tools = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
    core_chars = len(json.dumps(core_tools))
    core_names = {t["name"] for t in core_tools}
    assert core_chars <= 9500
    assert "crawl" not in core_names
    assert "export_to_postgres" not in core_names
    assert "audit_biometrics" not in core_names
    assert "cortexa_scrape_html" in core_names

    monkeypatch.setenv("CORTEXA_MCP_PROFILE", "full")
    full_tools = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
    assert len(full_tools) >= 39

    # Hidden/excluded tools must still dispatch cleanly even in core mode.
    monkeypatch.setenv("CORTEXA_MCP_PROFILE", "core")
    res_cache = srv.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "cache_redis_operation", "arguments": {"op": "set", "key": "k1", "value": "v1"}},
        }
    )
    assert res_cache["result"]["isError"] is False


def test_mcp_text_result_global_payload_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CORTEXA_MCP_MAX_RESULT_CHARS", raising=False)
    res = CortexaMCPServer._text_result({"big": "x" * 30_000})
    txt = res["content"][0]["text"]
    assert len(txt) <= 16_000
    parsed = json.loads(txt)
    assert parsed["truncated"] is True
    assert parsed["original_chars"] > 30_000
    assert "preview" in parsed

    monkeypatch.setenv("CORTEXA_MCP_MAX_RESULT_CHARS", "500")
    res_small = CortexaMCPServer._text_result({"big": "y" * 2000})
    txt_small = res_small["content"][0]["text"]
    assert len(txt_small) <= 500
    assert json.loads(txt_small)["truncated"] is True


def test_slim_browser_snapshot_caches_elements_and_caps_markdown() -> None:
    class _FakePage:
        url = "https://example.com/shop"

        async def evaluate(self, _script: str) -> List[Dict[str, Any]]:
            return [
                {
                    "ref_id": 1,
                    "tag": "button",
                    "text": "Buy Now",
                    "selector": "div.hero > button.primary-cta-very-long-selector",
                    "center_x": 120.0,
                    "center_y": 240.0,
                }
            ]

        async def content(self) -> str:
            long_body = " ".join(["Cortexa telemetry paragraph."] * 500)
            return f"<html><head><title>Shop</title></head><body><h1>Shop</h1><p>{long_body}</p></body></html>"

        async def title(self) -> str:
            return "Shop"

    mgr = LiveMCPSessionManager()
    session = LiveSession(
        session_id="s1",
        mode="persistent",
        profile_key="p1",
        context=object(),
        page=_FakePage(),
    )
    mgr._sessions["s1"] = session

    async def _run() -> None:
        snap = await mgr._async_get_snapshot("s1", max_markdown_chars=250, include_elements=False)
        assert "elements" not in snap
        assert 1 in session.indexed_elements
        assert "selector=" not in snap["indexed_summary"]
        assert "[1] <button>" in snap["indexed_summary"]
        assert snap["markdown_truncated"] is True
        assert snap["markdown_total_chars"] > 250
        assert len(snap["markdown"]) <= 250

        snap_full = await mgr._async_get_snapshot("s1", max_markdown_chars=250, include_elements=True)
        assert "elements" in snap_full
        assert len(snap_full["elements"]) == 1

    asyncio.run(_run())


def test_compact_audit_and_council_serialization() -> None:
    step = NavigationStep(
        step_index=0,
        url="https://shop.test/?gclid=GCLID_1",
        ts=1000.0,
        status_code=200,
        content_type="text/html",
        cookies=(("_fbp", "fb.1.123"), ("session_noise", "abc"), ("_gcl_aw", "GCL.1")),
        storage=(("gclid", "GCLID_1"), ("theme_pref", "dark"), ("_ttp", "tt1")),
    )
    rec = TelemetryRecord(
        step_index=0,
        url="https://graph.facebook.com/v19.0/123/events",
        ts=1001.0,
        kind=TelemetryKind.CAPI_JSON,
        status_code=200,
        content_type="application/json",
        payload={"data": [{"event_name": "Purchase", "event_id": "e1"}]},
    )
    summary = AdsAuditSummary(
        steps=(step,),
        accepted_records=(rec,),
        quarantined_records=(),
        dropped_events_count=0,
        truncated_records_count=0,
        deduplication=DeduplicationAuditReport(
            total_events=1,
            unique_events=1,
            duplicate_event_ids=(),
            missing_event_id_count=0,
            currency_mismatches=(),
            totals_by_currency={"USD": Decimal("99.00")},
        ),
        google_ads=GoogleAdsEnhancedAuditReport(
            initial_click_ids=(("gclid", "GCLID_1"),),
            persisted_click_ids=(("gclid", "GCLID_1"),),
            lost_click_ids=(),
            step_survival=((0, ("gclid",)),),
            valid_sha256_fields=("em",),
            invalid_sha256_fields=(),
            unhashed_pii_leaks=(),
            passed=True,
        ),
        audited_at_ts=1002.0,
    )
    audit_res = LiveFunnelAuditResult(
        target_url="https://shop.test/",
        entry_url_with_params="https://shop.test/?gclid=GCLID_1",
        summary=summary,
        detected_pixel_ids=("123",),
        detected_ga4_ids=("G-ABC",),
        detected_gtm_ids=("GTM-XYZ",),
        fbp_cookie_present=True,
        fbc_cookie_present=False,
        gcl_aw_cookie_present=True,
        blocked_heavy_assets=4,
        captured_beacon_count=1,
        script_urls_seen=("https://connect.facebook.net/en_US/fbevents.js",),
        markdown_report="# Audit Report",
    )

    compact = audit_res.to_compact_dict()
    assert "accepted_records" not in compact["summary"]
    assert compact["summary"]["accepted_records_count"] == 1
    assert [c[0] for c in compact["summary"]["steps"][0]["cookies"]] == ["_fbp", "_gcl_aw"]
    assert [s[0] for s in compact["summary"]["steps"][0]["storage"]] == ["gclid", "_ttp"]
    assert compact["tracking_ids"]["meta_pixel_ids"] == ["123"]

    op = ExpertOpinion(
        expert_id="exp1",
        role="Architect",
        domain=ExpertDomain.BACKEND_ARCH,
        source_backend="gemini_api",
        response_text="Long detailed architecture text " * 50,
    )
    verdict = CouncilVerdict(
        question="How to scale?",
        domain=ExpertDomain.BACKEND_ARCH,
        notebook_id=None,
        opinions=(op,),
        agreed_points=("Use bulkheads",),
        red_team_risks=(),
        degraded_warnings=(),
        recommended_actions=("Run pytest",),
        synthesized_markdown="# Verdict",
        decided_at_ts=1003.0,
    )
    compact_v = verdict.to_dict()
    assert "response_text" not in compact_v["opinions"][0]
    assert compact_v["opinions"][0]["response_chars"] == len(op.response_text)
    raw_v = verdict.to_dict(include_raw_opinions=True)
    assert raw_v["opinions"][0]["response_text"] == op.response_text


def test_facade_scrape_html_compact_by_default() -> None:
    facade = Cortexa()
    html = "<html><body><h1>Hello</h1><p>World content for distillation.</p><script>window.__NEXT_DATA__={\"a\":1};</script></body></html>"
    compact = facade.scrape_html("https://example.com/a", html)
    assert "rag_chunks" not in compact
    assert "hydration" not in compact
    assert "hydration_keys" in compact

    full = facade.scrape_html("https://example.com/a", html, include_chunks=True, include_hydration=True)
    assert "rag_chunks" in full
    assert "hydration" in full


def test_expert_council_v2_security_budget_personas_and_debate(tmp_path: Path) -> None:
    # 1. Inspect source for x-goog-api-key + maxOutputTokens + no ?key=
    src = inspect.getsource(GeminiAPIExpertProvider.query)
    assert "?key=" not in src
    assert "x-goog-api-key" in src
    assert "maxOutputTokens" in src

    # 2. LocalSkillsKnowledgeProvider top-5 ranking
    aci_dir = tmp_path / ".aci"
    aci_dir.mkdir(parents=True)
    with sqlite3.connect(str(aci_dir / "skills.db")) as conn:
        conn.execute(
            "CREATE TABLE skills (id INTEGER PRIMARY KEY, ticket_id TEXT, name TEXT, domain_template TEXT, workflow_steps_json TEXT, l_eval INTEGER)"
        )
        for i in range(1, 9):
            steps = json.dumps(["redis bulkhead cache" if i in (7, 8) else "unrelated step"])
            conn.execute(
                "INSERT INTO skills (id, ticket_id, name, domain_template, workflow_steps_json, l_eval) VALUES (?, ?, ?, ?, ?, 1)",
                (i, f"T-{i}", f"skill_{i}", "backend_arch", steps),
            )
        conn.commit()
    skill_op = LocalSkillsKnowledgeProvider(tmp_path).query(
        question="redis bulkhead", domain=ExpertDomain.BACKEND_ARCH, notebook_id=None, context_snippets=()
    )
    assert len(skill_op.citations) <= 5
    assert any("skill#8" in c for c in skill_op.citations)

    # 3. Real local HTTP server to test GeminiAPIExpertProvider headers, payload cap, and key redaction
    captured_requests: List[Dict[str, Any]] = []

    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            captured_requests.append(
                {
                    "path": self.path,
                    "api_key_hdr": self.headers.get("x-goog-api-key"),
                    "body": body,
                }
            )
            if "fail" in body["contents"][0]["parts"][0]["text"]:
                self.send_response(403)
                self.end_headers()
                self.wfile.write(b"forbidden")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            resp = {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": "# Architecture\n- Use token bucket\n- Enforce bulkhead\n[RISK] Unbounded payload"
                                }
                            ]
                        }
                    }
                ]
            }
            self.wfile.write(json.dumps(resp).encode("utf-8"))

        def log_message(self, _fmt: str, *_args: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    try:
        prov = GeminiAPIExpertProvider(
            api_key="AIzaFakeTestSecretKey1234567890",
            api_base_url=f"http://127.0.0.1:{port}",
        )
        council = MultiExpertCouncil([prov])
        verdict = council.consult(
            "Design rate limiter",
            domain=ExpertDomain.BACKEND_ARCH,
            context_snippets=("Z" * 1500,),
            debate_rounds=2,
        )
        assert len(captured_requests) == 2
        assert "?key=" not in captured_requests[0]["path"]
        assert captured_requests[0]["api_key_hdr"] == "AIzaFakeTestSecretKey1234567890"
        assert captured_requests[0]["body"]["generationConfig"]["maxOutputTokens"] == 1024
        prompt_sent = captured_requests[0]["body"]["contents"][0]["parts"][0]["text"]
        assert "[Domain Personas]" in prompt_sent
        assert "Z" * 700 not in prompt_sent
        assert any("Use token bucket" in pt for pt in verdict.agreed_points)

        err_op = prov.query(
            question="fail now", domain=ExpertDomain.GENERAL, notebook_id=None, context_snippets=()
        )
        assert err_op.degraded is True
        assert "AIzaFakeTestSecretKey1234567890" not in (err_op.error_detail or "")
    finally:
        server.shutdown()
        server.server_close()

    # 4. Multi-line extractor skips headings
    pts = _extract_key_points("Gemini said\n# Heading\n- Point A\n- Point B")
    assert pts == ["Point A", "Point B"]
