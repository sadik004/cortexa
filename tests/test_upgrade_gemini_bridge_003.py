"""Real zero-mock tests for UPGRADE-GEMINI-BRIDGE-003."""
from __future__ import annotations

import inspect
import json
import os
from pathlib import Path
import sqlite3
from typing import Optional, Sequence

from cortexa.brain.expert_council import (
    GeminiWebTutorProvider,
    LocalSkillsKnowledgeProvider,
    MultiExpertCouncil,
    build_cortexa_capability_manifest,
    parse_architect_directive,
)
from cortexa.contracts.models import (
    ArchitectDirective,
    ArchitectStrategy,
    ExpertDomain,
    ExpertOpinion,
)
from cortexa.gateways.mcp_server import CortexaMCPServer


def test_capability_manifest_size_and_atomic_markdown(tmp_path: Path) -> None:
    db_file = tmp_path / ".aci" / "skills.db"
    prov = LocalSkillsKnowledgeProvider(tmp_path)
    prov.record_anti_pattern("ads_tracking", "HTML /events", "Check text/html before CAPI path markers")
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS skills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                namespace TEXT,
                ticket_id TEXT,
                name TEXT,
                domain_template TEXT,
                target_template TEXT,
                workflow_json TEXT,
                l_eval INTEGER,
                created_at TEXT
            )
            """
        )
        conn.execute(
            "INSERT INTO skills (namespace, ticket_id, name, domain_template, target_template, workflow_json, l_eval, created_at) VALUES (?, ?, ?, ?, ?, ?, 1, ?)",
            ("ns", "T-1", "cortexa_test_verified_skill", "ads", "tgt", '["step1"]', "2026-11-27T00:00:00Z"),
        )
        conn.commit()

    md_out = tmp_path / "CORTEXA_MANIFEST.md"
    manifest = build_cortexa_capability_manifest(skills_db_path=db_file, write_markdown_path=md_out)
    assert 100 < len(manifest) <= 1800
    assert "audit_live_funnel" in manifest
    assert "consult_senior_architect" in manifest
    assert "cortexa_test_verified_skill" in manifest
    assert "Check text/html before CAPI path markers" in manifest
    assert md_out.is_file()
    assert md_out.read_text(encoding="utf-8").strip() == manifest.strip()


def test_parse_architect_directive_all_strategies() -> None:
    d_build = parse_architect_directive(
        "STRATEGY: BUILD_NEW_TOOL\n"
        "SAFETY_RULE: Never automate live Meta Ads UI; use Read-Only API.\n"
        "ACTION_PLAN:\n"
        "- Build meta_api_connector.py\n"
        "- Add pytest\n"
        "PROOF_COMMAND: pytest -q tests/test_meta_api.py",
        thread_url="https://gemini.google.com/app/abc123",
        rounds_used=2,
    )
    assert isinstance(d_build, ArchitectDirective)
    assert d_build.strategy == ArchitectStrategy.BUILD_NEW_TOOL
    assert d_build.action_steps == ("Build meta_api_connector.py", "Add pytest")
    assert d_build.proof_command == "pytest -q tests/test_meta_api.py"
    assert d_build.thread_url == "https://gemini.google.com/app/abc123"
    assert d_build.rounds_used == 2
    assert d_build.to_dict()["strategy"] == "BUILD_NEW_TOOL"

    d_use = parse_architect_directive("STRATEGY: USE_EXISTING\nACTION_PLAN:\n1. Call audit_live_funnel")
    assert d_use.strategy == ArchitectStrategy.USE_EXISTING
    assert d_use.action_steps == ("Call audit_live_funnel",)

    d_hitl = parse_architect_directive("Unclear response without headers")
    assert d_hitl.strategy == ArchitectStrategy.HITL_REQUIRED


def test_gemini_web_profile_thread_persistence_and_dom_waiter(tmp_path: Path, monkeypatch: object) -> None:
    # No hardcoded E:\aci-gate\chrome-profile
    src = inspect.getsource(GeminiWebTutorProvider.__init__)
    assert r"E:\aci-gate\chrome-profile" not in src

    prov_default = GeminiWebTutorProvider(tmp_path)
    assert prov_default.chrome_profile_dir == Path.home() / ".cortexa" / "chrome_profile"

    custom_prof = tmp_path / "custom_chrome"
    os.environ["CORTEXA_CHROME_PROFILE"] = str(custom_prof)
    try:
        prov_env = GeminiWebTutorProvider(tmp_path)
        assert prov_env.chrome_profile_dir == custom_prof
    finally:
        os.environ.pop("CORTEXA_CHROME_PROFILE", None)

    # Reject bare /app URL; accept only real /app/<chat_id> URL
    prov_default.save_thread("T-BARE", "https://gemini.google.com/app")
    assert "T-BARE" not in prov_default.load_threads()

    prov_default.save_thread("T-GEMINI-1", "https://gemini.google.com/app/thread999")
    loaded = prov_default.load_threads()
    assert loaded == {"T-GEMINI-1": "https://gemini.google.com/app/thread999"}

    q_src = inspect.getsource(GeminiWebTutorProvider.query)
    assert 'resource_type == "media"' in q_src
    assert "is_persistent_chat_url" in q_src

    wait_src = inspect.getsource(GeminiWebTutorProvider.wait_for_dom_stream_complete)
    assert "wait_for_function" in wait_src
    assert "time.sleep" not in wait_src
    assert "wait_for_timeout" not in wait_src


def test_anti_patterns_and_skill_metrics_tables(tmp_path: Path) -> None:
    prov = LocalSkillsKnowledgeProvider(tmp_path)
    row_id = prov.record_anti_pattern("stealth_browser", "CDP missing stealth", "Inject add_init_script in CDP mode")
    assert row_id >= 1
    prov.record_skill_outcome(7, passed=True)
    prov.record_skill_outcome(7, passed=False)

    with sqlite3.connect(str(tmp_path / ".aci" / "skills.db")) as conn:
        ap = conn.execute("SELECT domain, failure_signature, avoid_rule FROM anti_patterns WHERE id=?", (row_id,)).fetchone()
        sm = conn.execute("SELECT times_used, times_passed FROM skill_metrics WHERE skill_id=7").fetchone()
    assert ap == ("stealth_browser", "CDP missing stealth", "Inject add_init_script in CDP mode")
    assert sm == (2, 1)


def test_consult_senior_architect_rounds_and_mcp_dispatch(tmp_path: Path) -> None:
    class _StubArchitectProvider:
        expert_id = "stub_arch"
        role = "Architect"
        source_backend = "gemini_web_cdp"

        def __init__(self) -> None:
            self.calls: list[str] = []

        def query(
            self,
            *,
            question: str,
            domain: ExpertDomain,
            notebook_id: Optional[str],
            context_snippets: Sequence[str],
        ) -> ExpertOpinion:
            self.calls.append(question)
            if len(self.calls) == 1:
                body = "Need clarification."
            else:
                body = (
                    "STRATEGY: USE_EXISTING\n"
                    "SAFETY_RULE: Never touch production DB.\n"
                    "ACTION_PLAN:\n"
                    "- Run audit_live_funnel\n"
                    "PROOF_COMMAND: pytest -q"
                )
            return ExpertOpinion(
                expert_id=self.expert_id,
                role=self.role,
                domain=domain,
                source_backend=self.source_backend,
                response_text=body,
                citations=("gemini_web:https://gemini.google.com/app/t1",),
            )

    prov = _StubArchitectProvider()
    council = MultiExpertCouncil([prov])
    directive = council.consult_senior_architect("Audit shop funnel", ticket_id="T-9", max_rounds=5)
    assert directive.strategy == ArchitectStrategy.USE_EXISTING
    assert directive.rounds_used == 2
    assert "CORTEXA_CAPABILITIES" in prov.calls[0]
    assert "CORTEXA_CAPABILITIES" not in prov.calls[1]

    # MCP server core schema <= 9500 & includes consult_senior_architect
    srv = CortexaMCPServer()
    tools_resp = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert tools_resp is not None
    tools = tools_resp["result"]["tools"]
    assert len(json.dumps(tools)) <= 9500
    assert "consult_senior_architect" in {t["name"] for t in tools}

    call_resp = srv.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "consult_senior_architect",
                "arguments": {"goal": "Audit funnel", "use_gemini_web": False, "repo_root": str(tmp_path)},
            },
        }
    )
    assert call_resp is not None and call_resp["result"]["isError"] is False
    parsed = json.loads(call_resp["result"]["content"][0]["text"])
    assert "strategy" in parsed and "proof_command" in parsed
