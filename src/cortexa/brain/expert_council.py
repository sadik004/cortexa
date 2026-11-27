"""Multi-Expert Brain Council & Reality-Driven Curriculum Orchestrator.

Unifies:
- Grounded local verified skills (`.aci/skills.db`) & NotebookLM domain notebooks
- Fast parallel Gemini API (`GEMINI_API_KEY`) & Shared Chrome CDP Gemini Web Tutor experts
- Adversarial Red-Team risk extraction & explicit `degraded_warnings` audit trail (zero silent swallows)
- RealityDrivenCurriculum with hard `l_eval == 1` promotion lock (zero toy skill promotion)
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time
from typing import Any, Dict, List, Mapping, Optional, Protocol, Sequence, Tuple
import urllib.error
import urllib.request

from cortexa.contracts.models import (
    CouncilVerdict,
    CurriculumLevel,
    CurriculumStepStatus,
    ExpertDomain,
    ExpertOpinion,
)

_logger = logging.getLogger(__name__)

_DOMAIN_NOTEBOOK_ENV_MAP: Dict[ExpertDomain, str] = {
    ExpertDomain.ADS_TRACKING: "CORTEXA_NOTEBOOK_ADS",
    ExpertDomain.CAMPAIGN_ROAS: "CORTEXA_NOTEBOOK_ADS",
    ExpertDomain.STEALTH_BROWSER: "CORTEXA_NOTEBOOK_STEALTH",
    ExpertDomain.N8N_AUTOMATION: "CORTEXA_NOTEBOOK_N8N",
    ExpertDomain.GHL_REVOPS: "CORTEXA_NOTEBOOK_GHL",
    ExpertDomain.BACKEND_ARCH: "CORTEXA_NOTEBOOK_BACKEND",
    ExpertDomain.GENERAL: "NOTEBOOKLM_NOTEBOOK_ID",
}

_DOMAIN_PERSONAS: Dict[ExpertDomain, Tuple[str, str]] = {
    ExpertDomain.ADS_TRACKING: (
        "Senior Tracking & Attribution Architect (Meta Pixel/CAPI, sGTM, Consent Mode v2, Google Enhanced Conversions)",
        "Red-Team Systems Critic (detects false-quarantine traps, 1.5 GB WSL2 OOM risks, PII leaks, float drift, and mock gaming)",
    ),
    ExpertDomain.CAMPAIGN_ROAS: (
        "Principal Performance Media Buying Analyst (Creative Fatigue, Learning Limited, Break-Even ROAS/MER in Decimal math)",
        "Red-Team Financial & Attribution Critic (detects double-counted conversions, attribution window drift, and sample-size noise)",
    ),
    ExpertDomain.STEALTH_BROWSER: (
        "Stealth Browser & Anti-Bot Systems Architect (JA4/TLS, coherent fingerprints, single-browser CDP pooling, route abortion)",
        "Red-Team Anti-Detection Critic (detects cross-layer fingerprint leaks, ProcessSingleton locks, and magic sleeps)",
    ),
    ExpertDomain.N8N_AUTOMATION: (
        "Principal n8n Workflow & Webhook Engineer (idempotency, retry backoff, HMAC auth, batching, error triggers)",
        "Red-Team Reliability Critic (detects secret leaks, infinite loops, rate-limit crashes, and unvalidated JSON schemas)",
    ),
    ExpertDomain.GHL_REVOPS: (
        "GoHighLevel RevOps & Funnel Architect (UTM/GCLID hidden fields, Speed-to-Lead, CRM -> Offline CAPI sync)",
        "Red-Team Funnel QA Critic (detects multi-step UTM drops, broken booking widgets, and duplicate CRM contacts)",
    ),
    ExpertDomain.BACKEND_ARCH: (
        "Principal Clean-Architecture Backend Engineer (FastAPI 3-tier, Protocol repositories, O(1) DSA, Decimal math)",
        "Red-Team Security & Concurrency Critic (detects SQL injection, N+1 queries, race conditions, and silent exception swallows)",
    ),
    ExpertDomain.GENERAL: (
        "Principal Systems Engineer",
        "Red-Team Adversarial Architecture Critic",
    ),
}

_RISK_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("CRITICAL_FLAG", re.compile(r"\[CRITICAL\]|\[FAIL\]|\[RISK\]", re.IGNORECASE)),
    ("PII_EXPOSURE", re.compile(r"\bunhashed\b|\bpii\b|plaintext\s+(?:email|phone)", re.IGNORECASE)),
    ("MEMORY_OOM", re.compile(r"\boom\b|memory\s+leak|unbounded\s+buffer", re.IGNORECASE)),
    ("FALSE_QUARANTINE", re.compile(r"false[\s-]*(?:quarantine|positive)|204\s+no\s+content|1x1\s+gif", re.IGNORECASE)),
    ("ANTI_GAMING_RULE", re.compile(r"unittest\.mock|except:\s*pass|time\.sleep|shadowing", re.IGNORECASE)),
    ("SECURITY_LEAK", re.compile(r"hardcoded\s+(?:secret|key|password)|path\s+traversal|sql\s+injection", re.IGNORECASE)),
)


def parse_expert_domain(raw_domain: str | ExpertDomain) -> ExpertDomain:
    if isinstance(raw_domain, ExpertDomain):
        return raw_domain
    cleaned = str(raw_domain or "general").strip().lower()
    for member in ExpertDomain:
        if member.value == cleaned:
            return member
    return ExpertDomain.GENERAL


def resolve_notebook_id(
    domain: ExpertDomain,
    *,
    overrides: Optional[Mapping[ExpertDomain, str]] = None,
    env: Optional[Mapping[str, str]] = None,
) -> Optional[str]:
    if overrides and domain in overrides and str(overrides[domain]).strip():
        return str(overrides[domain]).strip()
    env_map = env if env is not None else os.environ
    specific_key = _DOMAIN_NOTEBOOK_ENV_MAP.get(domain, "NOTEBOOKLM_NOTEBOOK_ID")
    specific_val = str(env_map.get(specific_key, "")).strip()
    if specific_val:
        return specific_val
    fallback = str(env_map.get("NOTEBOOKLM_NOTEBOOK_ID", "")).strip()
    return fallback or None


def extract_risk_flags(text: str) -> Tuple[str, ...]:
    flags: List[str] = []
    for label, pattern in _RISK_PATTERNS:
        if pattern.search(text or ""):
            flags.append(label)
    return tuple(flags)


class ExpertProvider(Protocol):
    """Protocol for pluggable Multi-Expert Council reasoning or knowledge backends."""

    expert_id: str
    role: str
    source_backend: str

    def query(
        self,
        *,
        question: str,
        domain: ExpertDomain,
        notebook_id: Optional[str],
        context_snippets: Sequence[str],
    ) -> ExpertOpinion:
        """Query the expert backend and return a structured ExpertOpinion."""


class LocalSkillsKnowledgeProvider:
    """Grounded offline knowledge expert querying crystallized verified skills (l_eval=1) from .aci/skills.db."""

    def __init__(
        self,
        repo_root: str | Path,
        *,
        expert_id: str = "local_verified_skills",
        role: str = "Verified Skills & Institutional Memory Librarian",
    ) -> None:
        self.repo_root = Path(repo_root).resolve()
        self.expert_id = expert_id
        self.role = role
        self.source_backend = "aci_skills_sqlite"

    def query(
        self,
        *,
        question: str,
        domain: ExpertDomain,
        notebook_id: Optional[str],
        context_snippets: Sequence[str],
    ) -> ExpertOpinion:
        t0 = time.perf_counter()
        db_path = self.repo_root / ".aci" / "skills.db"
        if not db_path.is_file():
            return ExpertOpinion(
                expert_id=self.expert_id,
                role=self.role,
                domain=domain,
                source_backend=self.source_backend,
                response_text="No crystallized skills database found yet; proceed with fresh verification.",
                citations=(),
                risk_flags=(),
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                degraded=False,
            )

        q_tokens = {tok for tok in re.findall(r"[a-z0-9_]{3,}", f"{question} {domain.value}".lower())}
        matched_lines: List[str] = []
        citations: List[str] = []

        try:
            with sqlite3.connect(str(db_path)) as conn:
                cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(skills)").fetchall()}
                wf_col = "workflow_json" if "workflow_json" in cols else "workflow_steps_json"
                rows = conn.execute(
                    f"SELECT id, ticket_id, name, domain_template, {wf_col} FROM skills WHERE l_eval = 1 ORDER BY id DESC"
                ).fetchall()
            scored: List[Tuple[int, int, int, str, str, List[Any]]] = []
            for row in rows:
                skill_id, ticket_id, name, dom_tmpl, steps_json = row
                try:
                    steps = json.loads(steps_json)
                except json.JSONDecodeError as exc:
                    _logger.debug("Invalid workflow_steps_json for skill %s: %s", skill_id, exc)
                    steps = []
                blob = f"{name} {dom_tmpl} {' '.join(str(s) for s in steps)}".lower()
                overlap = sum(1 for tok in q_tokens if tok in blob)
                scored.append((overlap, int(skill_id), str(ticket_id), str(name), str(dom_tmpl), steps))

            scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
            positive = [item for item in scored if item[0] > 0]
            top_rows = (positive if positive else scored)[:5]
            for _overlap, skill_id, ticket_id, name, _dom_tmpl, steps in top_rows:
                citations.append(f"skill#{skill_id}:{ticket_id}:{name}")
                step_preview = "; ".join(str(s) for s in steps[:3])
                matched_lines.append(f"- **Skill #{skill_id} ({name})**: {step_preview}")
        except sqlite3.Error as exc:
            return ExpertOpinion(
                expert_id=self.expert_id,
                role=self.role,
                domain=domain,
                source_backend=self.source_backend,
                response_text="",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                degraded=True,
                error_detail=f"SQLite skills lookup error: {exc}",
            )

        body = (
            "Relevant verified institutional skills (L_eval=1):\n" + "\n".join(matched_lines)
            if matched_lines
            else "No verified skills stored yet."
        )
        return ExpertOpinion(
            expert_id=self.expert_id,
            role=self.role,
            domain=domain,
            source_backend=self.source_backend,
            response_text=body,
            citations=tuple(citations),
            risk_flags=extract_risk_flags(body),
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            degraded=False,
        )


def _redact_api_key(text: str, api_key: str) -> str:
    redacted = str(text)
    if api_key:
        redacted = redacted.replace(api_key, "[REDACTED]")
    redacted = re.sub(r"AIza[0-9A-Za-z\-_]{16,}", "[REDACTED]", redacted)
    redacted = re.sub(r"([?&]key=)[^&\s]+", r"\1[REDACTED]", redacted)
    return redacted


def _extract_key_points(response_text: str, max_points: int = 3) -> List[str]:
    bullets: List[str] = []
    prose: List[str] = []
    for raw_ln in response_text.splitlines():
        ln = raw_ln.strip()
        if not ln or ln.lower() == "gemini said":
            continue
        if ln.startswith("#"):
            continue
        cleaned = re.sub(r"^(?:[-*•]+|\d+[.)])\s*", "", ln).strip()
        if not cleaned:
            continue
        if ln != cleaned:
            bullets.append(cleaned[:240])
        else:
            prose.append(cleaned[:240])
    chosen = bullets[:max_points] if bullets else prose[:max_points]
    return chosen


class GeminiAPIExpertProvider:
    """Fast official Gemini REST API expert provider (stdlib urllib only, zero browser overhead)."""

    def __init__(
        self,
        *,
        expert_id: str = "gemini_api_specialist",
        role: str = "Domain Specialist Architect",
        api_key: Optional[str] = None,
        model: str = "gemini-2.5-flash",
        api_base_url: str = "https://generativelanguage.googleapis.com",
        timeout_s: float = 25.0,
    ) -> None:
        self.expert_id = expert_id
        self.role = role
        self.source_backend = "gemini_api"
        self.api_key = (api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")).strip()
        self.model = str(model).strip()
        self.api_base_url = str(api_base_url).rstrip("/")
        self.timeout_s = max(1.0, float(timeout_s))

    def query(
        self,
        *,
        question: str,
        domain: ExpertDomain,
        notebook_id: Optional[str],
        context_snippets: Sequence[str],
    ) -> ExpertOpinion:
        t0 = time.perf_counter()
        if not self.api_key:
            return ExpertOpinion(
                expert_id=self.expert_id,
                role=self.role,
                domain=domain,
                source_backend=self.source_backend,
                response_text="",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                degraded=True,
                error_detail="GEMINI_API_KEY is not configured; skipped Gemini API expert.",
            )

        ctx_block = "\n".join(str(s)[:600] for s in context_snippets[:4])
        prompt_text = (
            f"Role: {self.role}\n"
            f"Domain: {domain.value}\n"
            f"Grounded Context:\n{ctx_block}\n\n"
            f"Question:\n{question}\n\n"
            "Respond concisely with concrete architectural guidance and explicit [RISK] flags where applicable."
        )
        endpoint = f"{self.api_base_url}/v1beta/models/{self.model}:generateContent"
        payload = json.dumps(
            {
                "contents": [{"role": "user", "parts": [{"text": prompt_text}]}],
                "generationConfig": {"maxOutputTokens": 1024},
            },
            ensure_ascii=False,
        ).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=payload,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "User-Agent": "CortexaExpertCouncil/1.0",
                "x-goog-api-key": self.api_key,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                raw = json.loads(resp.read().decode("utf-8", errors="replace"))
            candidates = raw.get("candidates") or []
            parts = (
                candidates[0].get("content", {}).get("parts", [])
                if candidates and isinstance(candidates[0], dict)
                else []
            )
            text = "\n".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)).strip()
            if not text:
                return ExpertOpinion(
                    expert_id=self.expert_id,
                    role=self.role,
                    domain=domain,
                    source_backend=self.source_backend,
                    response_text="",
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                    degraded=True,
                    error_detail="Gemini API returned empty candidate parts.",
                )
            return ExpertOpinion(
                expert_id=self.expert_id,
                role=self.role,
                domain=domain,
                source_backend=self.source_backend,
                response_text=text,
                citations=(f"gemini_api:{self.model}",),
                risk_flags=extract_risk_flags(text),
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                degraded=False,
            )
        except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError, TimeoutError) as exc:
            return ExpertOpinion(
                expert_id=self.expert_id,
                role=self.role,
                domain=domain,
                source_backend=self.source_backend,
                response_text="",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                degraded=True,
                error_detail=_redact_api_key(f"Gemini API request failed: {exc}", self.api_key),
            )


class GeminiWebTutorProvider:
    """Connects to Gemini Web via aci-gate CortexaGeminiWebBridge (automatically reusing SharedChromeCDPHub)."""

    def __init__(
        self,
        repo_root: str | Path,
        *,
        chrome_profile_dir: Optional[str | Path] = None,
        target_url: str = "https://gemini.google.com/app",
        expert_id: str = "gemini_web_tutor",
        role: str = "Gemini Web Strategic Tutor & Red-Team Critic",
        headless: bool = False,
        response_timeout_ms: int = 90_000,
    ) -> None:
        self.repo_root = Path(repo_root).resolve()
        self.chrome_profile_dir = Path(chrome_profile_dir) if chrome_profile_dir else Path(r"E:\aci-gate\chrome-profile")
        self.target_url = target_url
        self.expert_id = expert_id
        self.role = role
        self.source_backend = "gemini_web_cdp"
        self.headless = bool(headless)
        self.response_timeout_ms = int(response_timeout_ms)

    def query(
        self,
        *,
        question: str,
        domain: ExpertDomain,
        notebook_id: Optional[str],
        context_snippets: Sequence[str],
    ) -> ExpertOpinion:
        t0 = time.perf_counter()
        try:
            from aci_gate.gemini_web_bridge import CortexaGeminiWebBridge
        except ImportError as exc:
            return ExpertOpinion(
                expert_id=self.expert_id,
                role=self.role,
                domain=domain,
                source_backend=self.source_backend,
                response_text="",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                degraded=True,
                error_detail=f"aci_gate package unavailable: {exc}",
            )

        ctx_block = "\n".join(context_snippets[:3])
        prompt = f"[ROLE: {self.role} | DOMAIN: {domain.value}]\n{ctx_block}\n\n{question}"
        try:
            with CortexaGeminiWebBridge(
                self.repo_root,
                chrome_profile_dir=self.chrome_profile_dir,
                target_url=self.target_url,
                headless=self.headless,
                response_timeout_ms=self.response_timeout_ms,
            ) as bridge:
                reply = bridge.chat_turn(prompt, new_thread=True)
            return ExpertOpinion(
                expert_id=self.expert_id,
                role=self.role,
                domain=domain,
                source_backend=self.source_backend,
                response_text=reply,
                citations=(f"gemini_web:{self.target_url}",),
                risk_flags=extract_risk_flags(reply),
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                degraded=False,
            )
        except Exception as exc:
            return ExpertOpinion(
                expert_id=self.expert_id,
                role=self.role,
                domain=domain,
                source_backend=self.source_backend,
                response_text="",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                degraded=True,
                error_detail=f"Gemini Web bridge degraded: {type(exc).__name__}: {exc}",
            )


class NotebookLMExpertProvider:
    """Grounded NotebookLM MCP stdio expert provider failing explicitly with degraded_warnings if unavailable."""

    def __init__(
        self,
        *,
        mcp_executable: Optional[str] = None,
        expert_id: str = "notebooklm_grounded_docs",
        role: str = "NotebookLM Grounded Documentation Expert",
        timeout_s: float = 30.0,
    ) -> None:
        default_exe = Path.home() / ".local" / "bin" / ("notebooklm-mcp.EXE" if os.name == "nt" else "notebooklm-mcp")
        self.mcp_executable = mcp_executable or str(default_exe)
        self.expert_id = expert_id
        self.role = role
        self.source_backend = "notebooklm_mcp"
        self.timeout_s = max(2.0, float(timeout_s))

    def query(
        self,
        *,
        question: str,
        domain: ExpertDomain,
        notebook_id: Optional[str],
        context_snippets: Sequence[str],
    ) -> ExpertOpinion:
        t0 = time.perf_counter()
        if not notebook_id:
            return ExpertOpinion(
                expert_id=self.expert_id,
                role=self.role,
                domain=domain,
                source_backend=self.source_backend,
                response_text="",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                degraded=True,
                error_detail=f"No NotebookLM notebook_id configured for domain '{domain.value}'.",
            )
        exe_path = Path(self.mcp_executable)
        if not exe_path.is_file():
            return ExpertOpinion(
                expert_id=self.expert_id,
                role=self.role,
                domain=domain,
                source_backend=self.source_backend,
                response_text="",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                degraded=True,
                error_detail=f"NotebookLM MCP executable not found at {exe_path}.",
            )

        rpc_payload = "\n".join(
            [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
                json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {
                            "name": "ask_question",
                            "arguments": {"question": question, "notebook_id": notebook_id},
                        },
                    }
                ),
            ]
        ) + "\n"
        try:
            proc = subprocess.run(
                [str(exe_path)],
                input=rpc_payload,
                capture_output=True,
                text=True,
                timeout=self.timeout_s,
            )
            lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
            for raw_ln in reversed(lines):
                parsed = json.loads(raw_ln)
                if parsed.get("id") == 2 and "result" in parsed:
                    content = parsed["result"].get("content") or []
                    text = "\n".join(
                        str(c.get("text", "")) for c in content if isinstance(c, dict)
                    ).strip()
                    if text:
                        return ExpertOpinion(
                            expert_id=self.expert_id,
                            role=self.role,
                            domain=domain,
                            source_backend=self.source_backend,
                            response_text=text,
                            citations=(f"notebooklm:{notebook_id}",),
                            risk_flags=extract_risk_flags(text),
                            latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                            degraded=False,
                        )
            return ExpertOpinion(
                expert_id=self.expert_id,
                role=self.role,
                domain=domain,
                source_backend=self.source_backend,
                response_text="",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                degraded=True,
                error_detail=f"NotebookLM MCP returned no answer (exit={proc.returncode}).",
            )
        except Exception as exc:
            return ExpertOpinion(
                expert_id=self.expert_id,
                role=self.role,
                domain=domain,
                source_backend=self.source_backend,
                response_text="",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                degraded=True,
                error_detail=f"NotebookLM query failed: {type(exc).__name__}: {exc}",
            )


class MultiExpertCouncil:
    """Orchestrates parallel domain experts + adversarial red-team synthesis with explicit degraded warnings."""

    def __init__(
        self,
        providers: Sequence[ExpertProvider],
        *,
        notebook_overrides: Optional[Mapping[ExpertDomain, str]] = None,
        max_workers: int = 4,
    ) -> None:
        self.providers: Tuple[ExpertProvider, ...] = tuple(providers)
        self.notebook_overrides = dict(notebook_overrides or {})
        self.max_workers = max(1, min(4, int(max_workers)))

    def consult(
        self,
        question: str,
        *,
        domain: str | ExpertDomain = ExpertDomain.GENERAL,
        context_snippets: Sequence[str] = (),
        now_ts: Optional[float] = None,
        debate_rounds: int = 1,
    ) -> CouncilVerdict:
        resolved_domain = parse_expert_domain(domain)
        nb_id = resolve_notebook_id(resolved_domain, overrides=self.notebook_overrides)
        decided_ts = float(now_ts if now_ts is not None else time.time())
        lead_role, critic_role = _DOMAIN_PERSONAS.get(
            resolved_domain, _DOMAIN_PERSONAS[ExpertDomain.GENERAL]
        )
        persona_snippet = (
            f"[Domain Personas] Lead Architect: {lead_role} | Red-Team Critic: {critic_role}"
        )
        base_snippets: Tuple[str, ...] = (
            persona_snippet,
            *(str(s)[:600] for s in context_snippets),
        )

        def _run_round(q_text: str, snippets: Sequence[str]) -> Tuple[ExpertOpinion, ...]:
            ordered: List[Optional[ExpertOpinion]] = [None] * len(self.providers)

            def _invoke(idx: int, prov: ExpertProvider) -> Tuple[int, ExpertOpinion]:
                t0 = time.perf_counter()
                try:
                    op = prov.query(
                        question=q_text,
                        domain=resolved_domain,
                        notebook_id=nb_id,
                        context_snippets=snippets,
                    )
                    return idx, op
                except Exception as exc:
                    _logger.warning("Expert provider '%s' raised unhandled error: %s", prov.expert_id, exc)
                    return idx, ExpertOpinion(
                        expert_id=prov.expert_id,
                        role=prov.role,
                        domain=resolved_domain,
                        source_backend=prov.source_backend,
                        response_text="",
                        latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                        degraded=True,
                        error_detail=f"{type(exc).__name__}: {exc}",
                    )

            if self.providers:
                with ThreadPoolExecutor(max_workers=min(self.max_workers, len(self.providers))) as pool:
                    futures = [pool.submit(_invoke, idx, prov) for idx, prov in enumerate(self.providers)]
                    for fut in as_completed(futures):
                        idx, opinion = fut.result()
                        ordered[idx] = opinion
            return tuple(op for op in ordered if op is not None)

        opinions = _run_round(question, base_snippets)
        rounds = max(1, int(debate_rounds))
        if rounds >= 2 and any(not op.degraded for op in opinions):
            r1_digest_lines: List[str] = []
            for op in opinions:
                if op.degraded:
                    continue
                pts = _extract_key_points(op.response_text, max_points=2)
                risks_str = "; ".join(op.risk_flags[:2]) if op.risk_flags else "none"
                r1_digest_lines.append(
                    f"[{op.role}] Points: {' | '.join(pts) or 'N/A'} | Risks: {risks_str}"
                )
            r2_snippet = "[Round 1 Digest]\n" + "\n".join(r1_digest_lines)
            r2_question = (
                f"{question}\n\n[Round 2 Critique & Consensus as {critic_role} / {lead_role}]: "
                "Challenge Round 1 assumptions and produce final consensus."
            )
            r2_opinions = _run_round(r2_question, (persona_snippet, r2_snippet[:600], *(str(s)[:600] for s in context_snippets[:2])))
            if any(not op.degraded for op in r2_opinions):
                opinions = r2_opinions

        agreed_points: List[str] = []
        red_team_risks: List[str] = []
        degraded_warnings: List[str] = []
        recommended_actions: List[str] = []

        seen_risks: set[str] = set()
        for op in opinions:
            if op.degraded:
                degraded_warnings.append(
                    f"[{op.expert_id}/{op.source_backend}] {op.error_detail or 'Provider degraded'}"
                )
                continue
            pts = _extract_key_points(op.response_text, max_points=3)
            for pt in pts:
                agreed_points.append(f"{op.role}: {pt}")
            for rf in op.risk_flags:
                tag = f"{rf} (flagged by {op.expert_id})"
                if tag not in seen_risks:
                    seen_risks.add(tag)
                    red_team_risks.append(tag)

        if red_team_risks:
            recommended_actions.append(
                "Resolve all flagged red-team risks in deterministic unit tests before implementation."
            )
        if degraded_warnings:
            recommended_actions.append(
                "Review degraded expert backends (e.g. configure GEMINI_API_KEY or NotebookLM notebook_id) for full coverage."
            )
        recommended_actions.append(
            f"Validate final implementation for domain '{resolved_domain.value}' behind aci-gate (L_eval = 1)."
        )

        md_lines = [
            f"# Cortexa Multi-Expert Council Verdict — `{resolved_domain.value}`",
            "",
            f"- **Question:** {question}",
            f"- **Domain Personas:** {lead_role} + {critic_role}",
            f"- **NotebookLM ID:** `{nb_id or 'unconfigured'}`",
            f"- **Experts Consulted:** {len(opinions)} ({sum(1 for o in opinions if not o.degraded)} healthy, {len(degraded_warnings)} degraded)",
            "",
            "## Key Points",
        ]
        for pt in agreed_points or ["No healthy external expert opinion returned."]:
            md_lines.append(f"- {pt}")
        md_lines.extend(["", "## Red-Team Risks"])
        for rk in red_team_risks or ["None flagged."]:
            md_lines.append(f"- {rk}")
        if degraded_warnings:
            md_lines.extend(["", "## Degraded Provider Warnings"])
            for dw in degraded_warnings:
                md_lines.append(f"- {dw}")
        md_lines.extend(["", "## Recommended Actions"])
        for act in recommended_actions:
            md_lines.append(f"- {act}")

        return CouncilVerdict(
            question=question,
            domain=resolved_domain,
            notebook_id=nb_id,
            opinions=opinions,
            agreed_points=tuple(agreed_points),
            red_team_risks=tuple(red_team_risks),
            degraded_warnings=tuple(degraded_warnings),
            recommended_actions=tuple(recommended_actions),
            synthesized_markdown="\n".join(md_lines),
            decided_at_ts=decided_ts,
        )


def default_agency_curriculum() -> Tuple[CurriculumLevel, ...]:
    """Canonical Reality-Driven Cortexa Agency Mastery Curriculum (grounded in real systems, zero toy homework)."""
    return (
        CurriculumLevel(
            level_id="L1_ADS_TRACKING",
            domain=ExpertDomain.ADS_TRACKING,
            title="Meta Pixel/CAPI Deduplication & Google Ads Enhanced Conversions Auditor",
            real_world_target="src/cortexa/brain/ads_auditor.py",
            acceptance_checks=(
                "HTTP 204 and 1x1 GIF beacons bypass 32-char HTML DataQuarantineGate",
                "Decimal(str(raw)) currency parity validation with zero float drift",
                "GCLID/gbraid/wbraid persistence and SHA-256 PII leak detection",
            ),
            status=CurriculumStepStatus.PASSED,
            skill_name="cortexa_ads_auditor_beacon_quarantine_and_dedup",
        ),
        CurriculumLevel(
            level_id="L2_LIVE_FUNNEL_QA",
            domain=ExpertDomain.ADS_TRACKING,
            title="Live Stealth Browser Funnel Sniffer & Cortexa MCP Tool",
            real_world_target="https://www.allbirds.com + local Broken Shop Gym",
            acceptance_checks=(
                "FunnelAuditResourceFilter allows trackers/WAF while aborting heavy media",
                "audit_live_funnel exposed over Cortexa MCP stdio with notifications/initialized compliance",
            ),
            status=CurriculumStepStatus.PASSED,
            skill_name="cortexa_live_funnel_auditor_and_mcp_stdio_bridge",
        ),
        CurriculumLevel(
            level_id="L3_SHARED_CDP_HUB",
            domain=ExpertDomain.STEALTH_BROWSER,
            title="Single Persistent Chrome CDP Hub (Lock-Free Multi-Client Sharing)",
            real_world_target="src/cortexa/session/chrome_cdp_hub.py",
            acceptance_checks=(
                "Auto-skips busy port 9222 and shares 1 Chrome PID across Cortexa + Gemini Web Bridge",
                "Client disconnect closes only its tab and preserves shared Chrome daemon",
            ),
            status=CurriculumStepStatus.PASSED,
            skill_name="cortexa_single_persistent_chrome_cdp_hub",
        ),
        CurriculumLevel(
            level_id="L4_CONSENT_AND_EMQ",
            domain=ExpertDomain.ADS_TRACKING,
            title="GDPR Consent Mode v2 Pre/Post Cookie Audit & Meta EMQ Scorer",
            real_world_target="Live EU/Shopify storefront with Consent banner",
            acceptance_checks=(
                "Detects illegal tracking cookies/pixels fired BEFORE user consent click",
                "Computes weighted Meta Event Match Quality (EMQ) score from user_data fields",
            ),
            status=CurriculumStepStatus.READY,
        ),
        CurriculumLevel(
            level_id="L5_CAMPAIGN_ROAS_N8N_GHL",
            domain=ExpertDomain.CAMPAIGN_ROAS,
            title="Campaign Fatigue / Break-Even ROAS Math & n8n/GHL Webhook Auditor",
            real_world_target="Real Meta Ads Insights CSV + local n8n workflow JSON",
            acceptance_checks=(
                "Flags Frequency>3.5 fatigue, Learning Limited (<50 conv/wk), and Break-Even CPA bleed in Decimal",
                "Audits n8n JSON for hardcoded secrets, missing retries, and live webhook execution",
            ),
            status=CurriculumStepStatus.READY,
        ),
    )


class RealityDrivenCurriculum:
    """Persistent level tracker enforcing hard `l_eval == 1` skill promotion (blocks toy homework)."""

    def __init__(self, ledger_path: str | Path) -> None:
        self.ledger_path = Path(ledger_path)
        self._levels: Dict[str, CurriculumLevel] = {}
        self._load_or_init()

    def _load_or_init(self) -> None:
        if self.ledger_path.is_file():
            raw = json.loads(self.ledger_path.read_text(encoding="utf-8"))
            for item in raw.get("levels", []):
                lvl = CurriculumLevel(
                    level_id=str(item["level_id"]),
                    domain=parse_expert_domain(item["domain"]),
                    title=str(item["title"]),
                    real_world_target=str(item["real_world_target"]),
                    acceptance_checks=tuple(str(c) for c in item.get("acceptance_checks", [])),
                    status=CurriculumStepStatus(str(item["status"])),
                    skill_name=(str(item["skill_name"]) if item.get("skill_name") else None),
                )
                self._levels[lvl.level_id] = lvl
            return

        for lvl in default_agency_curriculum():
            self._levels[lvl.level_id] = lvl
        self._save()

    def _save(self) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"levels": [lvl.to_dict() for lvl in self._levels.values()]}
        tmp = self.ledger_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp, self.ledger_path)

    def list_levels(self) -> Tuple[CurriculumLevel, ...]:
        return tuple(self._levels.values())

    def next_ready_level(self) -> Optional[CurriculumLevel]:
        for lvl in self._levels.values():
            if lvl.status in (CurriculumStepStatus.READY, CurriculumStepStatus.IN_PROGRESS):
                return lvl
        return None

    def mark_level_passed(self, level_id: str, *, l_eval: int, skill_name: str) -> CurriculumLevel:
        """Hard-locked promotion: requires verified machine exam (l_eval == 1) and crystallized skill_name."""
        if int(l_eval) != 1:
            raise ValueError(
                f"Cannot promote curriculum level {level_id!r}: requires hard exam pass (l_eval == 1), got {l_eval}."
            )
        clean_skill = str(skill_name or "").strip()
        if not clean_skill:
            raise ValueError(f"Cannot promote curriculum level {level_id!r}: crystallized skill_name is required.")
        if level_id not in self._levels:
            raise KeyError(f"Unknown curriculum level_id: {level_id!r}")

        prev = self._levels[level_id]
        updated = CurriculumLevel(
            level_id=prev.level_id,
            domain=prev.domain,
            title=prev.title,
            real_world_target=prev.real_world_target,
            acceptance_checks=prev.acceptance_checks,
            status=CurriculumStepStatus.PASSED,
            skill_name=clean_skill,
        )
        self._levels[level_id] = updated
        self._save()
        return updated

    def build_homework_brief(self, level_id: str) -> str:
        if level_id not in self._levels:
            raise KeyError(f"Unknown curriculum level_id: {level_id!r}")
        lvl = self._levels[level_id]
        checks = "\n".join(f"- {c}" for c in lvl.acceptance_checks)
        return (
            f"[HOMEWORK BRIEF: {lvl.level_id} | DOMAIN: {lvl.domain.value}]\n"
            f"Objective: {lvl.title}\n"
            f"Real-World Target: {lvl.real_world_target}\n"
            f"Hard Acceptance Criteria (requires aci-gate L_eval=1):\n{checks}"
        )

    def build_tuition_prompt(
        self,
        level_id: str,
        *,
        error_signature: str,
        reflexions: Sequence[str],
    ) -> str:
        if level_id not in self._levels:
            raise KeyError(f"Unknown curriculum level_id: {level_id!r}")
        lvl = self._levels[level_id]
        lessons = "\n".join(f"- {r}" for r in reflexions[:3]) or "- (no prior reflexions)"
        return (
            f"[TUITION ESCALATION — BLOCKED_PIVOT on {lvl.level_id}]\n"
            f"Domain: {lvl.domain.value} | Target: {lvl.real_world_target}\n"
            f"Error Signature: {error_signature}\n"
            f"Prior Failed Attempts (Reflexion):\n{lessons}\n\n"
            "Act as Senior Architect Tutor: pinpoint the root cause and provide a minimal, zero-mock, "
            "arch_gate-compliant architectural fix without weakening any test assertions."
        )
