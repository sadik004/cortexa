"""L5 Zero-Mock Integration Tests: Campaign ROAS/Fatigue Decimal Engine & n8n/GHL Webhook Auditor.

Strict invariants:
- Zero unittest.mock / MagicMock / AsyncMock / patch.
- Zero time.sleep / asyncio.sleep(N).
- Real CSV/JSON parsing, real Decimal arithmetic, real local ThreadingHTTPServer webhook receiver.
"""
from __future__ import annotations

import json
import threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Tuple

from cortexa.brain.campaign_roas_auditor import (
    CampaignRoasFatigueEngine,
    GhlWebhookAuditor,
    N8nWorkflowAuditor,
)
from cortexa.contracts.models import AutomationAuditSeverity, CampaignFlagType
from cortexa.cortexa_facade import Cortexa
from cortexa.gateways.mcp_server import CortexaMCPServer


def _start_local_webhook_server() -> Tuple[ThreadingHTTPServer, str, List[Dict[str, Any]]]:
    received: List[Dict[str, Any]] = []

    class _WebhookHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8", errors="replace")
            try:
                body = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                body = {"raw": raw}
            received.append({"path": self.path, "body": body})
            if self.path == "/fail":
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":false,"error":"downstream_unavailable"}')
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true,"accepted":true}')

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _WebhookHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}", received


def test_l5_campaign_roas_csv_and_json_decimal_flags() -> None:
    """Real Meta CSV + Google JSON audit with exact Decimal math and all 3 deterministic flags."""
    meta_csv = (
        "Campaign ID,Campaign name,Amount spent (USD),Purchase conversion value,Impressions,Link clicks,Purchases,Frequency,Days\n"
        "cmp_scale,PROS_Scale_Winner,1000.00,4000.00,50000,1500,80,1.80,7\n"
        "cmp_fatigue,RETARG_Fatigued_Ad,500.00,1500.00,40000,320,60,4.20,7\n"
        "cmp_bleed_zero,COLD_ZeroConv_Bleed,120.50,0.00,10000,200,0,2.10,7\n"
        "cmp_bleed_roas,COLD_LowRoas_Learn,600.00,900.00,30000,450,15,2.50,7\n"
    )
    engine = CampaignRoasFatigueEngine()
    # gross_margin = 0.40 => Break-Even ROAS = 1 / 0.40 = 2.5000; AOV = 100 => Break-Even CPA = 40.00
    report = engine.audit_csv(
        meta_csv,
        gross_margin=Decimal("0.40"),
        average_order_value=Decimal("100.00"),
    )

    assert report.read_only_hitl is True
    assert report.break_even_roas == Decimal("2.5000")
    assert report.break_even_cpa == Decimal("40.00")
    assert report.total_spend == Decimal("2220.50")
    assert report.total_revenue == Decimal("6400.00")
    assert report.total_conversions == Decimal("155.00")
    assert report.mer == Decimal("2.8822")  # 6400.00 / 2220.50 = 2.8822337...

    by_id = {r.campaign_id: r for r in report.rows}

    # 1. Healthy scaling campaign: ROAS=4.0000 >= 2.5, freq=1.8, weekly_conv=80 >= 50
    winner = by_id["cmp_scale"]
    assert winner.flags == ()
    assert winner.roas == Decimal("4.0000")
    assert winner.ctr_pct == Decimal("3.00")
    assert winner.cpa == Decimal("12.50")

    # 2. Fatigued campaign: freq=4.2 > 3.5 AND ctr_pct=0.80% < 1.00%
    fatigued = by_id["cmp_fatigue"]
    assert CampaignFlagType.AD_FATIGUE in fatigued.flags
    assert CampaignFlagType.WASTED_SPEND_BLEED not in fatigued.flags

    # 3. Zero-conversion bleed: spend 120.50 > break_even_cpa 40.00 + learning limited (<50/wk)
    zero_bleed = by_id["cmp_bleed_zero"]
    assert CampaignFlagType.WASTED_SPEND_BLEED in zero_bleed.flags
    assert CampaignFlagType.LEARNING_LIMITED in zero_bleed.flags
    assert zero_bleed.cpa is None

    # 4. Low-ROAS + Learning Limited: ROAS=1.5000 < 2.5000 and 15 conv/wk < 50
    low_roas = by_id["cmp_bleed_roas"]
    assert low_roas.roas == Decimal("1.5000")
    assert CampaignFlagType.WASTED_SPEND_BLEED in low_roas.flags
    assert CampaignFlagType.LEARNING_LIMITED in low_roas.flags

    # Verify JSON parsing with exact Decimal (classic 0.1 + 0.2 == 0.3 float-drift check)
    google_json = json.dumps(
        {
            "data": [
                {
                    "campaign_id": "gads_1",
                    "campaign_name": "Search_Brand_Exact",
                    "platform": "google",
                    "cost": "0.10",
                    "conversion value": "0.30",
                    "impressions": 100,
                    "clicks": 10,
                    "conversions": "60",
                    "frequency": "1.2",
                    "days": 7,
                },
                {
                    "campaign_id": "gads_2",
                    "campaign_name": "Search_Brand_Exact_2",
                    "platform": "google",
                    "cost": "0.20",
                    "conversion value": "0.60",
                    "impressions": 100,
                    "clicks": 10,
                    "conversions": "60",
                    "frequency": "1.1",
                    "days": 7,
                },
            ]
        }
    )
    g_report = engine.audit_json(google_json, gross_margin="0.50")
    assert g_report.total_spend == Decimal("0.30")
    assert g_report.total_revenue == Decimal("0.90")
    assert g_report.mer == Decimal("3.0000")
    assert g_report.flagged_count == 0


def test_l5_n8n_workflow_auditor_vulnerable_vs_clean() -> None:
    """Detect hardcoded secrets (without leaking raw secret), missing retries, missing errorTrigger, and orphans."""
    raw_secret_stripe = "sk_live_99999999999999999999"
    raw_secret_bearer = "Bearer super_secret_token_1234567890"
    vulnerable_workflow = {
        "name": "Leaky Lead Sync",
        "nodes": [
            {"id": "1", "name": "GHL Webhook", "type": "n8n-nodes-base.webhook", "parameters": {}},
            {
                "id": "2",
                "name": "Push To CRM",
                "type": "n8n-nodes-base.httpRequest",
                "parameters": {
                    "url": "https://api.example.local/leads",
                    "headerParameters": {
                        "parameters": [
                            {"name": "Authorization", "value": raw_secret_bearer},
                            {"name": "X-Stripe-Key", "value": raw_secret_stripe},
                        ]
                    },
                },
            },
            {
                "id": "3",
                "name": "Orphan Slack Alert",
                "type": "n8n-nodes-base.slack",
                "parameters": {"channel": "#alerts"},
            },
        ],
        "connections": {
            "GHL Webhook": {"main": [[{"node": "Push To CRM", "type": "main", "index": 0}]]}
        },
        "settings": {},
    }

    auditor = N8nWorkflowAuditor()
    bad_report = auditor.audit_workflow(vulnerable_workflow)
    assert bad_report.severity == AutomationAuditSeverity.CRITICAL
    assert bad_report.passed is False
    assert len(bad_report.hardcoded_secret_nodes) >= 2
    assert "Push To CRM" in bad_report.missing_retry_nodes
    assert bad_report.has_error_trigger is False
    assert "Orphan Slack Alert" in bad_report.orphan_nodes

    # Security invariant: raw secret strings MUST NEVER appear in serialized report output.
    serialized = json.dumps(bad_report.to_dict())
    assert raw_secret_stripe not in serialized
    assert raw_secret_bearer not in serialized

    clean_workflow = {
        "name": "Hardened Lead Sync",
        "nodes": [
            {"id": "1", "name": "GHL Webhook", "type": "n8n-nodes-base.webhook", "parameters": {}},
            {
                "id": "2",
                "name": "Push To CRM",
                "type": "n8n-nodes-base.httpRequest",
                "retryOnFail": True,
                "parameters": {
                    "url": "https://api.example.local/leads",
                    "headerParameters": {
                        "parameters": [
                            {"name": "Authorization", "value": "={{ 'Bearer ' + $env.CRM_API_TOKEN }}"}
                        ]
                    },
                },
            },
            {"id": "3", "name": "Error Handler", "type": "n8n-nodes-base.errorTrigger", "parameters": {}},
        ],
        "connections": {
            "GHL Webhook": {"main": [[{"node": "Push To CRM", "type": "main", "index": 0}]]}
        },
        "settings": {},
    }
    good_report = auditor.audit_workflow(clean_workflow)
    assert good_report.severity == AutomationAuditSeverity.PASS
    assert good_report.passed is True
    assert good_report.hardcoded_secret_nodes == ()
    assert good_report.missing_retry_nodes == ()
    assert good_report.has_error_trigger is True
    assert good_report.orphan_nodes == ()


def test_l5_ghl_webhook_auditor_and_real_local_http_delivery() -> None:
    """Audit GHL attribution, duplicate dedup keys, and real local ThreadingHTTPServer delivery."""
    server, base_url, received = _start_local_webhook_server()
    try:
        auditor = GhlWebhookAuditor()
        raw_email = "alice.lead@example.com"
        payloads = [
            {
                "email": raw_email,
                "phone": "+1 (555) 123-4567",
                "attributionSource": {"utm_source": "facebook", "fbclid": "fb.1.12345"},
            },
            {
                "email": "ALICE.LEAD@EXAMPLE.COM",
                "phone": "+1 555 999 0000",
                "gclid": "GCLID_TEST_999",
            },
            {
                # Missing attribution + missing email/phone dedup keys
                "firstName": "GhostLead",
            },
        ]

        report = auditor.audit_payloads(
            payloads,
            live_webhook_url=f"{base_url}/ghl-hook",
            live_webhook_payload={"event": "lead_created", "utm_source": "google", "gclid": "G123"},
            allow_private=True,
        )
        assert report.total_payloads == 3
        assert report.missing_attribution_indices == (2,)
        assert report.missing_dedup_key_indices == (2,)
        assert len(report.duplicate_dedup_keys) == 1
        assert report.duplicate_dedup_keys[0].startswith("email:")
        assert raw_email not in json.dumps(report.to_dict())
        assert report.live_webhook_checked is True
        assert report.live_webhook_delivered is True
        assert report.live_webhook_status == 200
        assert report.severity == AutomationAuditSeverity.CRITICAL  # missing dedup key on index 2
        assert len(received) == 1
        assert received[0]["path"] == "/ghl-hook"

        # Clean payload + failing HTTP 500 endpoint must report CRITICAL live failure
        fail_report = auditor.audit_payloads(
            [{"email": "unique@example.com", "utm_source": "meta", "fbclid": "fb_ok"}],
            live_webhook_url=f"{base_url}/fail",
            allow_private=True,
        )
        assert fail_report.live_webhook_checked is True
        assert fail_report.live_webhook_delivered is False
        assert fail_report.live_webhook_status == 500
        assert fail_report.severity == AutomationAuditSeverity.CRITICAL
        assert fail_report.passed is False

        # Clean payload + healthy HTTP 200 endpoint must PASS
        ok_report = auditor.audit_payloads(
            [{"email": "unique@example.com", "utm_source": "meta", "fbclid": "fb_ok"}],
            live_webhook_url=f"{base_url}/ghl-hook",
            allow_private=True,
        )
        assert ok_report.severity == AutomationAuditSeverity.PASS
        assert ok_report.passed is True
        assert ok_report.live_webhook_delivered is True
    finally:
        server.shutdown()
        server.server_close()


def test_l5_facade_and_mcp_server_tools_end_to_end() -> None:
    """Verify Cortexa facade methods and CortexaMCPServer JSON-RPC dispatch for L5 tools."""
    server, base_url, _ = _start_local_webhook_server()
    mcp = CortexaMCPServer()
    try:
        # 1. Verify tools/list exposes both new HITL read-only MCP tools
        list_resp = mcp.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
        assert list_resp is not None
        tool_names = {t["name"] for t in list_resp["result"]["tools"]}
        assert "audit_campaign_roas" in tool_names
        assert "audit_n8n_ghl_automation" in tool_names

        # 2. Call audit_campaign_roas via MCP JSON-RPC
        roas_resp = mcp.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "audit_campaign_roas",
                    "arguments": {
                        "gross_margin": "0.50",
                        "average_order_value": "80.00",
                        "rows": [
                            {
                                "campaign_id": "mcp_c1",
                                "campaign_name": "MCP_Fatigue_Test",
                                "spend": "200.00",
                                "revenue": "300.00",
                                "impressions": 20000,
                                "clicks": 100,
                                "conversions": "10",
                                "frequency": "4.10",
                                "days": 7,
                            }
                        ],
                    },
                },
            }
        )
        assert roas_resp is not None
        assert roas_resp["result"]["isError"] is False
        roas_payload = json.loads(roas_resp["result"]["content"][0]["text"])
        assert roas_payload["read_only_hitl"] is True
        assert roas_payload["break_even_roas"] == "2.0000"
        assert roas_payload["ad_fatigue_count"] == 1
        assert roas_payload["learning_limited_count"] == 1
        assert roas_payload["wasted_spend_bleed_count"] == 1

        # 3. Call audit_n8n_ghl_automation via MCP JSON-RPC with real local HTTP webhook
        auto_resp = mcp.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "audit_n8n_ghl_automation",
                    "arguments": {
                        "n8n_workflow": {
                            "name": "MCP Clean WF",
                            "nodes": [
                                {"name": "Hook", "type": "n8n-nodes-base.webhook", "parameters": {}},
                                {
                                    "name": "Send",
                                    "type": "n8n-nodes-base.httpRequest",
                                    "retryOnFail": True,
                                    "parameters": {"url": "https://api.local/hook"},
                                },
                                {"name": "Err", "type": "n8n-nodes-base.errorTrigger", "parameters": {}},
                            ],
                            "connections": {"Hook": {"main": [[{"node": "Send", "type": "main", "index": 0}]]}},
                        },
                        "ghl_payloads": [{"email": "lead@brand.com", "utm_source": "google", "gclid": "G99"}],
                        "live_webhook_url": f"{base_url}/mcp-ghl",
                        "allow_private": True,
                    },
                },
            }
        )
        assert auto_resp is not None
        assert auto_resp["result"]["isError"] is False
        auto_payload = json.loads(auto_resp["result"]["content"][0]["text"])
        assert auto_payload["read_only_hitl"] is True
        assert auto_payload["n8n_report"]["passed"] is True
        assert auto_payload["ghl_report"]["passed"] is True
        assert auto_payload["ghl_report"]["live_webhook_status"] == 200

        # 4. Direct Cortexa facade check
        facade_out = Cortexa.audit_campaign_roas(
            gross_margin="0.25",
            rows=[{"campaign_id": "f1", "spend": "100", "revenue": "500", "impressions": 1000, "clicks": 30, "conversions": 60, "frequency": 1.5}],
        )
        assert facade_out["break_even_roas"] == "4.0000"
        assert facade_out["flagged_count"] == 0
    finally:
        mcp.close()
        server.shutdown()
        server.server_close()
