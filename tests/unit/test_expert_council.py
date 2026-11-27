"""Zero-mock unit & local-HTTP integration tests for MultiExpertCouncil and RealityDrivenCurriculum."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import threading
from typing import Optional, Sequence, Tuple

import pytest

from cortexa.brain.expert_council import (
    GeminiAPIExpertProvider,
    LocalSkillsKnowledgeProvider,
    MultiExpertCouncil,
    RealityDrivenCurriculum,
    resolve_notebook_id,
)
from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.contracts.models import (
    CurriculumStepStatus,
    ExpertDomain,
    ExpertOpinion,
)
from cortexa.gateways.mcp_server import CortexaMCPServer


def _start_gemini_api_fixture_server() -> Tuple[ThreadingHTTPServer, str]:
    """Real local HTTP server speaking the Google Gemini REST generateContent JSON protocol."""

    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length).decode("utf-8", errors="replace")
            req_json = json.loads(raw_body)
            prompt = req_json["contents"][0]["parts"][0]["text"]
            reply = (
                "Architecture verified: isolate HTTP 204 beacons from HTML quarantine. "
                "[RISK] Avoid unhashed PII and watch 1.5 GB WSL2 OOM memory bounds.\n"
                f"Echoed prompt length={len(prompt)}"
            )
            resp_bytes = json.dumps(
                {"candidates": [{"content": {"parts": [{"text": reply}]}}]}
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(resp_bytes)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


class _FailingRedTeamProvider:
    """Real deterministic failing provider to verify explicit degraded_warnings (zero mocks, zero silent swallow)."""

    expert_id = "offline_notebook_probe"
    role = "Offline Notebook Probe"
    source_backend = "notebooklm_mcp"

    def query(
        self,
        *,
        question: str,
        domain: ExpertDomain,
        notebook_id: Optional[str],
        context_snippets: Sequence[str],
    ) -> ExpertOpinion:
        raise ConnectionError("NotebookLM socket offline")


def _seed_verified_skills_db(repo_root: Path) -> None:
    db_path = repo_root / ".aci" / "skills.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE skills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id TEXT NOT NULL,
                name TEXT NOT NULL,
                domain_template TEXT NOT NULL,
                workflow_json TEXT NOT NULL,
                l_eval INTEGER NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO skills (ticket_id, name, domain_template, workflow_json, l_eval) VALUES (?, ?, ?, ?, ?)",
            (
                "ADS-AUDIT-001",
                "cortexa_ads_auditor_beacon_quarantine_and_dedup",
                "forensic_ads_qa",
                json.dumps(["Bypass 32-char HTML gate for HTTP 204 and 1x1 GIF beacons", "Use Decimal(str(raw))"]),
                1,
            ),
        )


def test_multi_expert_council_parallel_gemini_api_skills_and_degraded_audit_trail(tmp_path: Path) -> None:
    _seed_verified_skills_db(tmp_path)
    server, base_url = _start_gemini_api_fixture_server()
    try:
        skills_provider = LocalSkillsKnowledgeProvider(tmp_path)
        gemini_provider = GeminiAPIExpertProvider(
            expert_id="gemini_ads_critic",
            role="Ads Architecture Red-Team Critic",
            api_key="local-fixture-key",
            model="gemini-2.5-flash",
            api_base_url=base_url,
        )
        failing_provider = _FailingRedTeamProvider()

        council = MultiExpertCouncil(
            [skills_provider, gemini_provider, failing_provider],
            notebook_overrides={ExpertDomain.ADS_TRACKING: "nb-ads-forensic-001"},
        )
        fixed_now = 1_700_000_000.0
        verdict = council.consult(
            "How should Consent Mode v2 interact with Meta Pixel beacons?",
            domain=ExpertDomain.ADS_TRACKING,
            context_snippets=("Use FunnelAuditResourceFilter",),
            now_ts=fixed_now,
        )

        assert verdict.decided_at_ts == fixed_now
        assert verdict.domain == ExpertDomain.ADS_TRACKING
        assert verdict.notebook_id == "nb-ads-forensic-001"
        assert len(verdict.opinions) == 3

        # Grounded verified skill retrieved cleanly
        assert any("skill#1:ADS-AUDIT-001" in c for op in verdict.opinions for c in op.citations)
        # Real local HTTP Gemini API response parsed + risk flags extracted!
        assert any("CRITICAL_FLAG" in r for r in verdict.red_team_risks)
        assert any("PII_EXPOSURE" in r for r in verdict.red_team_risks)
        assert any("MEMORY_OOM" in r for r in verdict.red_team_risks)
        # Failing provider captured explicitly in degraded_warnings (never silently swallowed!)
        assert len(verdict.degraded_warnings) == 1
        assert "ConnectionError: NotebookLM socket offline" in verdict.degraded_warnings[0]
        assert "Cortexa Multi-Expert Council Verdict" in verdict.synthesized_markdown
    finally:
        server.shutdown()
        server.server_close()


def test_notebook_id_resolution_and_reality_driven_curriculum_hard_lock(tmp_path: Path) -> None:
    env = {
        "NOTEBOOKLM_NOTEBOOK_ID": "nb-default-999",
        "CORTEXA_NOTEBOOK_ADS": "nb-ads-111",
    }
    assert resolve_notebook_id(ExpertDomain.ADS_TRACKING, env=env) == "nb-ads-111"
    assert resolve_notebook_id(ExpertDomain.N8N_AUTOMATION, env=env) == "nb-default-999"

    ledger = tmp_path / ".aci" / "curriculum.json"
    curr = RealityDrivenCurriculum(ledger)
    assert ledger.is_file()
    nxt = curr.next_ready_level()
    assert nxt is not None
    assert nxt.level_id == "L4_CONSENT_AND_EMQ"

    # Hard lock: cannot promote without l_eval == 1 or empty skill_name
    with pytest.raises(ValueError, match="l_eval == 1"):
        curr.mark_level_passed("L4_CONSENT_AND_EMQ", l_eval=0, skill_name="fake_skill")
    with pytest.raises(ValueError, match="skill_name"):
        curr.mark_level_passed("L4_CONSENT_AND_EMQ", l_eval=1, skill_name="  ")

    brief = curr.build_homework_brief("L4_CONSENT_AND_EMQ")
    assert "L4_CONSENT_AND_EMQ" in brief
    tuition = curr.build_tuition_prompt(
        "L4_CONSENT_AND_EMQ",
        error_signature="AssertionError: pre-consent _fbp fired",
        reflexions=("Tried waiting for networkidle only",),
    )
    assert "BLOCKED_PIVOT" in tuition
    assert "pre-consent _fbp fired" in tuition

    promoted = curr.mark_level_passed(
        "L4_CONSENT_AND_EMQ", l_eval=1, skill_name="cortexa_consent_mode_v2_and_emq"
    )
    assert promoted.status == CurriculumStepStatus.PASSED
    assert promoted.skill_name == "cortexa_consent_mode_v2_and_emq"

    # Reload from disk proves atomic persistence
    reloaded = RealityDrivenCurriculum(ledger)
    nxt2 = reloaded.next_ready_level()
    assert nxt2 is not None
    assert nxt2.level_id == "L5_CAMPAIGN_ROAS_N8N_GHL"


def test_mcp_server_consult_expert_council_tool_dispatch(tmp_path: Path) -> None:
    _seed_verified_skills_db(tmp_path)
    srv = CortexaMCPServer()
    assert "consult_expert_council" in {t["name"] for t in srv.list_tools()}

    resp = srv.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 99,
            "method": "tools/call",
            "params": {
                "name": "consult_expert_council",
                "arguments": {
                    "question": "Audit Meta Pixel HTTP 204 beacon handling",
                    "domain": "ads_tracking",
                    "repo_root": str(tmp_path),
                    "include_skills": True,
                    "use_gemini_api": False,
                    "use_gemini_web": False,
                    "use_notebooklm": False,
                    "include_raw": True,
                },
            },
        }
    )
    assert resp is not None
    assert resp["result"]["isError"] is False
    body = json.loads(resp["result"]["content"][0]["text"])
    assert body["domain"] == "ads_tracking"
    assert len(body["opinions"]) == 1
    assert body["opinions"][0]["degraded"] is False
    assert "cortexa_ads_auditor_beacon_quarantine_and_dedup" in body["opinions"][0]["response_text"]


def test_gemini_web_tutor_provider_headless_default_and_mcp_schema(tmp_path: Path) -> None:
    from cortexa.brain.expert_council import GeminiWebTutorProvider

    default_provider = GeminiWebTutorProvider(tmp_path)
    assert default_provider.headless is False

    headless_provider = GeminiWebTutorProvider(tmp_path, headless=True)
    assert headless_provider.headless is True

    tools_by_name = {t["name"]: t for t in CortexaMCPServer.list_tools(profile="full")}
    council_schema = tools_by_name["consult_expert_council"]["inputSchema"]["properties"]
    assert "headless" in council_schema
    assert council_schema["headless"]["type"] == "boolean"
    assert council_schema["headless"]["default"] is False


def test_arch_gate_clean_for_m3_expert_council_files() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    gate = ArchitectureAndAntiGamingGate(repo_root / "src" / "cortexa")
    report = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)
    relevant = [
        v
        for v in report.violations
        if v.file_path in (
            "contracts/models.py",
            "brain/__init__.py",
            "brain/expert_council.py",
            "gateways/mcp_server.py",
        )
    ]
    assert relevant == [], f"arch_gate violations: {relevant}"

    test_src = Path(__file__).read_text(encoding="utf-8")
    test_violations = gate.audit_source_text(
        test_src,
        virtual_rel_path="tests/unit/test_expert_council.py",
        check_mock=True,
        check_stubs=True,
    )
    assert test_violations == [], f"Test arch_gate violations: {test_violations}"
