"""Zero-mock red-team regression tests for FIX-REDTEAM-WAVE1-008."""
from __future__ import annotations

import contextlib
import importlib.util
import json
import sqlite3
import threading
import urllib.error
import urllib.request
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Tuple
from urllib.parse import quote

import pytest

from cortexa.brain.campaign_roas_auditor import (
    CampaignFlagType,
    CampaignRoasFatigueEngine,
    GhlWebhookAuditor,
    N8nWorkflowAuditor,
    _to_decimal,
)
from cortexa.brain.expert_council import (
    ArchitectStrategy,
    ExpertDomain,
    GeminiWebTutorProvider,
    LocalSkillsKnowledgeProvider,
    MultiExpertCouncil,
    NotebookLMExpertProvider,
    _atomic_write_text,
    parse_architect_directive,
)
from cortexa.contracts.exceptions import CortexaError
from cortexa.contracts.models import AuthServiceProfile
from cortexa.session.chrome_cdp_hub import SharedChromeCDPHub
from cortexa.session.hybrid_auth_manager import (
    DotEnvCredentialVault,
    HybridAuthSessionManager,
    _parse_dotenv_file,
    verify_dotenv_gitignored,
)

_LAUNCHER_PATH = Path(__file__).resolve().parents[1] / "scripts" / "chrome_desktop_launcher.pyw"


def _load_launcher_module():
    spec = importlib.util.spec_from_file_location("chrome_desktop_launcher_mod", _LAUNCHER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_launcher_security_headers_and_cdp_hub_header(tmp_path: Path) -> None:
    mod = _load_launcher_module()
    assert mod._LauncherHTTPServer.allow_reuse_address is False
    assert hasattr(mod, "_LAUNCH_LOCK")

    server = mod._LauncherHTTPServer(("127.0.0.1", 0), mod.LauncherHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        # 1. Invalid Host header -> 403
        req_bad_host = urllib.request.Request(f"{base}/health", headers={"Host": "evil.com:9229"})
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req_bad_host, timeout=2.0)
        assert exc_info.value.code == 403

        # 2. Origin header present -> 403
        req_origin = urllib.request.Request(
            f"{base}/health",
            headers={"Host": "127.0.0.1:9229", "Origin": "https://evil.com"},
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info2:
            urllib.request.urlopen(req_origin, timeout=2.0)
        assert exc_info2.value.code == 403

        # 3. POST /launch-chrome without X-Cortexa-Launcher: 1 -> 403
        req_no_hdr = urllib.request.Request(
            f"{base}/launch-chrome",
            data=b"{}",
            method="POST",
            headers={"Host": "127.0.0.1:9229"},
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info3:
            urllib.request.urlopen(req_no_hdr, timeout=2.0)
        assert exc_info3.value.code == 403

        # 4. Valid GET /health with allowed Host
        req_ok = urllib.request.Request(f"{base}/health", headers={"Host": "127.0.0.1:9229"})
        with urllib.request.urlopen(req_ok, timeout=2.0) as resp:
            assert resp.status == 200
    finally:
        server.shutdown()
        server.server_close()

    # Verify SharedChromeCDPHub sends X-Cortexa-Launcher: 1
    captured_headers: Dict[str, str] = {}

    class _CaptureHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            for k, v in self.headers.items():
                captured_headers[k.lower()] = v
            body = json.dumps({"status": "ERROR"}).encode("utf-8")
            self.send_response(500)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    cap_srv = ThreadingHTTPServer(("127.0.0.1", 0), _CaptureHandler)
    cap_port = cap_srv.server_address[1]
    cap_thread = threading.Thread(target=cap_srv.serve_forever, daemon=True)
    cap_thread.start()
    try:
        hub = SharedChromeCDPHub(
            profile_dir=tmp_path / "chrome_profile",
            preferred_port=65430,
            desktop_launcher_url=f"http://127.0.0.1:{cap_port}",
        )
        assert hub._try_desktop_launcher() is None
        assert captured_headers.get("x-cortexa-launcher") == "1"
    finally:
        cap_srv.shutdown()
        cap_srv.server_close()


def test_hybrid_auth_redaction_dotenv_and_url_path_match(tmp_path: Path) -> None:
    secret_val = "S3cr3t!Pass&99"
    vault = DotEnvCredentialVault(environ={"MY_API_KEY": secret_val, "SHORT_TOK": "abc"})
    assert vault.get_api_token(["SHORT_TOK"]) == ("SHORT_TOK", "abc")
    assert "abc" not in vault._tracked_secret_values

    raw = (
        f"Authorization: Bearer eyJhbGciOi.secret123 Basic dXNlcjpwYXNz "
        f'password="RealPass99" {{"password": "JsonPass1"}} url={quote(secret_val, safe="")}'
    )
    sanitized = vault.sanitize_text(raw)
    for leaked in ("eyJhbGciOi", "dXNlcjpwYXNz", "RealPass99", "JsonPass1", quote(secret_val, safe="")):
        assert leaked not in sanitized

    with pytest.raises(CortexaError):
        vault.assert_no_secrets_in_prompt(f"token={quote(secret_val, safe='')}")
    with pytest.raises(CortexaError):
        vault.assert_no_secrets_in_prompt("Authorization: Bearer abcdef123456")

    # UTF-8 BOM + inline comments
    env_file = tmp_path / ".env"
    env_file.write_bytes(b'\xef\xbb\xbfFOO=bar # inline comment\nQUOTED="baz#keep" # trailing\n')
    parsed = _parse_dotenv_file(env_file)
    assert parsed["FOO"] == "bar"
    assert parsed["QUOTED"] == "baz#keep"

    # Negation order & inferred git root
    (tmp_path / ".git").mkdir()
    (tmp_path / ".gitignore").write_text("*.env\n!.env\n", encoding="utf-8")
    assert verify_dotenv_gitignored(dotenv_path=env_file) is False
    (tmp_path / ".gitignore").write_text("!.env\n.env\n", encoding="utf-8")
    assert verify_dotenv_gitignored(dotenv_path=env_file) is True

    # Query param ?next=/dashboard must NOT count as authenticated
    class _FakePage:
        def __init__(self, url: str) -> None:
            self.url = url

    mgr = HybridAuthSessionManager(vault=vault)
    profile = AuthServiceProfile(
        service_name="app",
        login_url="https://example.com/login",
        authenticated_url_markers=("/dashboard",),
    )
    assert mgr._is_page_authenticated(_FakePage("https://example.com/login?next=/dashboard"), profile) is False
    assert mgr._is_page_authenticated(_FakePage("https://example.com/dashboard"), profile) is True


def test_roas_csv_leadgen_n8n_and_ghl_ssrf(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        _to_decimal("NaN")
    with pytest.raises(ValueError):
        _to_decimal("Infinity")

    engine = CampaignRoasFatigueEngine()
    csv_data = (
        "\ufeffcampaign_name,spend,revenue,conversions,impressions,clicks,extra\n"
        "LeadGen1,100,0,10,5000,150,x,overflow_col\n"
        "Total,100,0,10,5000,150\n"
        "All,100,0,10,5000,150\n"
    )
    rows = engine.parse_insights_csv(csv_data)
    assert len(rows) == 1
    assert None not in rows[0]

    rep_ok = engine.audit_rows(rows, gross_margin=Decimal("0.5"), target_cpa=Decimal("20"))
    assert rep_ok.total_spend == Decimal("100")
    assert CampaignFlagType.WASTED_SPEND_BLEED not in rep_ok.rows[0].flags

    rep_bleed = engine.audit_rows(rows, gross_margin=Decimal("0.5"), target_cpa=Decimal("5"))
    assert CampaignFlagType.WASTED_SPEND_BLEED in rep_bleed.rows[0].flags

    # n8n expression + array string + name/value pair secrets
    wf = {
        "name": "sec_wf",
        "nodes": [
            {
                "name": "HTTP",
                "type": "n8n-nodes-base.httpRequest",
                "parameters": {
                    "expr": "={{ 'Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.abc123def456' }}",
                    "arr": ["sk_live_1234567890abcdef"],
                    "headers": [{"name": "X-API-Key", "value": "super_secret_key_99"}],
                },
            }
        ],
        "connections": {},
    }
    n8n_rep = N8nWorkflowAuditor().audit_workflow(wf)
    assert len(n8n_rep.hardcoded_secret_nodes) == 3

    # GHL SSRF block & safe healthcheck payload
    ghl = GhlWebhookAuditor()
    with pytest.raises(ValueError):
        ghl.verify_live_webhook("http://169.254.169.254/latest/meta-data/", {"a": 1})
    with pytest.raises(ValueError):
        ghl.verify_live_webhook("http://10.0.0.1:9999/hook", {"a": 1})

    received_bodies: List[Dict[str, Any]] = []

    class _GhlHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8")
            received_bodies.append(json.loads(raw))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, format: str, *args: object) -> None:
            return

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _GhlHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        ghl_rep = ghl.audit_payloads(
            [{"email": "alice@example.com", "utm_source": "meta"}],
            live_webhook_url=f"http://127.0.0.1:{port}/hook",
            allow_private=True,
        )
        assert ghl_rep.live_webhook_delivered is True
        assert received_bodies == [{"event": "cortexa_ghl_healthcheck"}]
    finally:
        srv.shutdown()
        srv.server_close()


def test_expert_council_markdown_url_sqlite_and_atomic(tmp_path: Path) -> None:
    d = parse_architect_directive(
        "**STRATEGY:** `BUILD_NEW_TOOL`\n"
        "**SAFETY_RULE:** Read-only API\n"
        "**ACTION_PLAN:**\n"
        "- Step 1\n"
        "**PROOF_COMMAND:** `pytest -q`"
    )
    assert d.strategy == ArchitectStrategy.BUILD_NEW_TOOL
    assert d.action_steps == ("Step 1",)
    assert d.proof_command == "pytest -q"

    assert GeminiWebTutorProvider.is_persistent_chat_url("https://gemini.google.com/u/2/app/8cde3620b38d21e1")
    assert not GeminiWebTutorProvider.is_persistent_chat_url("https://evil.com/app/12345678")
    assert not GeminiWebTutorProvider.is_persistent_chat_url("https://gemini.google.com/app/settings")

    # LocalSkillsKnowledgeProvider without skills table + anti_patterns
    provider = LocalSkillsKnowledgeProvider(tmp_path)
    provider.record_anti_pattern(ExpertDomain.BACKEND_ARCH.value, "SQLITE_LOCK", "Close connections with contextlib.closing")
    op = provider.query(
        question="How to avoid sqlite lock?",
        domain=ExpertDomain.BACKEND_ARCH,
        notebook_id=None,
        context_snippets=(),
    )
    assert op.degraded is False
    assert "SQLITE_LOCK" in op.response_text

    # Explicit HITL_REQUIRED stops in Round 1
    class _HitlProvider:
        expert_id = "hitl_stub"
        role = "Stub"
        source_backend = "stub"

        def __init__(self) -> None:
            self.calls: List[Tuple[str, Tuple[str, ...]]] = []

        def query(self, *, question: str, domain: ExpertDomain, notebook_id: Any, context_snippets: Any):
            self.calls.append((question, tuple(context_snippets)))
            from cortexa.contracts.models import ExpertOpinion
            return ExpertOpinion(
                expert_id="hitl_stub",
                role="Stub",
                domain=domain,
                source_backend="stub",
                response_text="STRATEGY: HITL_REQUIRED\nSAFETY_RULE: Manual check\nACTION_PLAN:\n- Review manually",
                degraded=False,
            )

    stub = _HitlProvider()
    council = MultiExpertCouncil(providers=[stub])
    directive = council.consult_senior_architect("Fix bug", max_rounds=3)
    assert directive.strategy == ArchitectStrategy.HITL_REQUIRED
    assert len(stub.calls) == 1
    assert stub.calls[0][1] == ()

    # Atomic write
    target_txt = tmp_path / "atomic.txt"
    _atomic_write_text(target_txt, "hello")
    assert target_txt.read_text(encoding="utf-8") == "hello"


def test_polish_wave1_008b_edge_cases(tmp_path: Path) -> None:
    # 1. sanitize -> assert_no_secrets_in_prompt roundtrip + inline # without space + dir _infer_git_root
    vault = DotEnvCredentialVault(environ={"TOK": "RealSecret99"})
    sanitized = vault.sanitize_text('Authorization: Bearer eyJsecret123 password="RealPass"')
    vault.assert_no_secrets_in_prompt(sanitized)

    env_file = tmp_path / "sub" / ".env"
    env_file.parent.mkdir(parents=True)
    env_file.write_text("MY_PASS=P@ss#1234\nOTHER=ok # comment\n", encoding="utf-8")
    parsed = _parse_dotenv_file(env_file)
    assert parsed["MY_PASS"] == "P@ss#1234"
    assert parsed["OTHER"] == "ok"

    (tmp_path / ".git").mkdir(exist_ok=True)
    (tmp_path / ".gitignore").write_text(".env\n", encoding="utf-8")
    assert verify_dotenv_gitignored(dotenv_path=env_file.parent) is True

    # 2. SSRF blocks 127.0.0.1 and 100.64.0.1 when allow_private=False + audit_csv/json target_cpa + Total:
    ghl = GhlWebhookAuditor()
    for blocked in ("http://127.0.0.1:9229/launch-chrome", "http://100.64.0.1/hook"):
        with pytest.raises(ValueError):
            ghl._validate_webhook_url(blocked, allow_private=False)

    engine = CampaignRoasFatigueEngine()
    csv_txt = "Campaign,spend,revenue,conversions,impressions,clicks\nLG,100,0,10,5000,150\nTOTAL: summary,100,0,10,5000,150\n"
    rep_csv = engine.audit_csv(csv_txt, gross_margin=Decimal("0.5"), target_cpa=Decimal("20"))
    assert len(rep_csv.rows) == 1 and rep_csv.total_spend == Decimal("100")
    assert CampaignFlagType.WASTED_SPEND_BLEED not in rep_csv.rows[0].flags

    json_txt = json.dumps([{"campaign_name": "LG", "spend": "100", "revenue": "0", "conversions": "10", "impressions": 5000, "clicks": 150}])
    rep_json = engine.audit_json(json_txt, gross_margin=Decimal("0.5"), target_cpa=Decimal("5"))
    assert CampaignFlagType.WASTED_SPEND_BLEED in rep_json.rows[0].flags

    # 3. Directive preserves glob * and __file__, strict netloc + case-insensitive /app/Settings & /app/Extensions
    d = parse_architect_directive(
        "**STRATEGY**: USE_EXISTING\n"
        "**PROOF_COMMAND:** pytest tests/test_*.py -q\n"
        "**ACTION_PLAN:**\n- Check __file__\n"
    )
    assert d.strategy == ArchitectStrategy.USE_EXISTING
    assert d.proof_command == "pytest tests/test_*.py -q"
    assert d.action_steps == ("Check __file__",)

    for bad_url in (
        "https://gemini.google.com/app/Settings",
        "https://gemini.google.com/app/Extensions",
        "https://evil@gemini.google.com/app/abcdef123456",
        "https://gemini.google.com:8443/app/abcdef123456",
    ):
        assert not GeminiWebTutorProvider.is_persistent_chat_url(bad_url)
