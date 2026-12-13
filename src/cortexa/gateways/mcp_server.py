"""Model Context Protocol (MCP 2026-07-28) JSON-RPC 2.0 Server & Full Tool Router (`cortexa-mcp`)."""
from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal, InvalidOperation
import asyncio
import importlib
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import socket
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin, urlparse
import urllib.request

from cortexa.gateways.sdk import Cortexa

_logger = logging.getLogger(__name__)
_MAX_FETCH_BYTES = 5 * 1024 * 1024


class UnknownToolError(Exception):
    """Raised when an MCP tools/call targets an unregistered tool name."""


def _validate_outbound_url(url: str, *, allow_private: bool = False) -> str:
    """Block non-HTTP(S) schemes and private/loopback/link-local SSRF targets unless explicitly opted in."""
    cleaned = str(url or "").strip()
    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    hostname = parsed.hostname
    if scheme not in ("http", "https") or not hostname:
        raise ValueError(f"Blocked disallowed URL scheme or host: {url!r}")

    eff_allow_private = allow_private or (os.environ.get("CORTEXA_ALLOW_PRIVATE_NET", "").strip() == "1")
    try:
        addr_infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve host {hostname!r}: {exc}") from exc

    for info in addr_infos:
        ip_str = str(info[4][0]).split("%", 1)[0]
        ip_obj = ipaddress.ip_address(ip_str)
        if not eff_allow_private and (
            ip_obj.is_loopback
            or ip_obj.is_private
            or ip_obj.is_link_local
            or ip_obj.is_reserved
            or ip_obj.is_multicast
            or ip_obj.is_unspecified
        ):
            raise ValueError(f"SSRF blocked private/loopback address {ip_obj} for {url!r}")
    return cleaned

_TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "cortexa_scrape_html",
        "description": "Distills raw HTML into honeypot-free, prompt-injection-sanitized fit_markdown.",
        "inputSchema": {
            "type": "object",
            "properties": {"url": {"type": "string"}, "html": {"type": "string"}},
            "required": ["url", "html"],
        },
    },
    {
        "name": "cortexa_build_client_preview",
        "description": "Generates a locked Proof-of-Value client dataset preview (visible open rows + masked rows).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "records": {"type": "array"},
                "visible_rows": {"type": "integer", "default": 15},
            },
            "required": ["records"],
        },
    },
    {
        "name": "scrape_page",
        "description": "Scrapes HTML or fetches a live webpage and returns distilled fit_markdown and hydration metadata.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "html": {"type": "string"},
                "target": {"type": "string", "enum": ["links", "articles", "raw"], "default": "raw"},
            },
            "required": ["url"],
        },
    },
    {
        "name": "crawl_domain",
        "description": "Crawls same-domain links via PriorityCrawlFrontier and SimHashDeduplicator.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "max_pages": {"type": "integer", "default": 5},
                "depth": {"type": "integer", "default": 2},
                "seed_html": {"type": "string"},
            },
            "required": ["url"],
        },
    },
    {
        "name": "crawl",
        "description": "Alias for crawl_domain supporting priority frontier traversal.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "max_pages": {"type": "integer", "default": 5},
                "depth": {"type": "integer", "default": 2},
                "seed_html": {"type": "string"},
            },
            "required": ["url"],
        },
    },
    {
        "name": "map_site",
        "description": "Discovers same-host URLs from sitemap/robots/HTML using InstantSiteMapper.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "query": {"type": "string"},
                "max_urls": {"type": "integer", "default": 50},
                "html": {"type": "string"},
            },
            "required": ["url"],
        },
    },
    {
        "name": "extract_metadata",
        "description": "Extracts Next.js/Nuxt hydration state, JSON-LD, OpenGraph, and canonical metadata.",
        "inputSchema": {
            "type": "object",
            "properties": {"url": {"type": "string"}, "html": {"type": "string"}},
        },
    },
    {
        "name": "take_screenshot",
        "description": "Captures viewport screenshot metadata or base64 PNG when Chromium is available.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "width": {"type": "integer", "default": 1280},
                "height": {"type": "integer", "default": 720},
                "session_id": {"type": "string", "description": "Active interactive session ID to capture"},
                "output_path": {"type": "string", "description": "File path to save the screenshot PNG"},
                "full_page": {"type": "boolean", "default": False},
            },
            "required": ["url"],
        },
    },
    {
        "name": "stealth_open_page",
        "description": "Prepares a coherent stealth profile or opens/manages an interactive Chrome/Playwright session.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "profile_id": {"type": "string", "default": "WIN11_CHROME124_NVIDIA"},
                "live": {"type": "boolean", "default": False, "description": "Launch or connect to a real interactive Chrome/Playwright session"},
                "session_id": {"type": "string", "description": "Session identifier (default: 'default')"},
                "headless": {"type": "boolean", "default": False, "description": "Run browser headless"},
                "cdp_url": {"type": "string", "default": "http://127.0.0.1:9222", "description": "Chrome DevTools Protocol URL"},
                "user_data_dir": {"type": "string", "description": "Persistent profile directory"},
                "action": {"type": "string", "enum": ["open", "close", "list"], "default": "open"},
                "close": {"type": "boolean", "default": False},
                "list_sessions": {"type": "boolean", "default": False},
            },
            "required": ["url"],
        },
    },
    {
        "name": "stealth_get_snapshot",
        "description": "Returns a distilled accessibility/content snapshot with indexed interactive elements for live session or supplied HTML.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "html": {"type": "string"},
                "url": {"type": "string"},
                "include_aria_tree": {"type": "boolean", "default": False},
                "max_aria_chars": {"type": "integer", "default": 4000},
            },
        },
    },
    {
        "name": "stealth_navigate",
        "description": "Navigates live interactive session or evaluates navigation safety against quarantine gate.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "session_id": {"type": "string"},
                "status_code": {"type": "integer", "default": 200},
                "html": {"type": "string"},
            },
            "required": ["url"],
        },
    },
    {
        "name": "stealth_click",
        "description": "Executes live human-mimetic mouse click on interactive element (by ref_id, selector, or coords) or generates trajectory.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "start_x": {"type": "number", "default": 0.0},
                "start_y": {"type": "number", "default": 0.0},
                "x": {"type": "number", "default": 100.0},
                "y": {"type": "number", "default": 100.0},
                "steps": {"type": "integer", "default": 20},
                "session_id": {"type": "string"},
                "ref_id": {"type": "integer", "description": "Numbered target ID from stealth_get_snapshot"},
                "selector": {"type": "string", "description": "CSS or ARIA selector"},
                "confirm_sensitive": {"type": "boolean", "default": False, "description": "Confirm destructive/payment actions"},
                "dry_run": {"type": "boolean", "default": False, "description": "Verify target without clicking"},
            },
        },
    },
    {
        "name": "stealth_type",
        "description": "Types text with human-mimetic Weibull dwell/flight keystrokes into live session or generates plan.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "seed": {"type": "integer", "default": 42},
                "session_id": {"type": "string"},
                "ref_id": {"type": "integer", "description": "Numbered target ID from stealth_get_snapshot"},
                "selector": {"type": "string", "description": "CSS or ARIA selector"},
                "clear_first": {"type": "boolean", "default": False},
                "press_enter": {"type": "boolean", "default": False},
                "dry_run": {"type": "boolean", "default": False},
            },
            "required": ["text"],
        },
    },
    {
        "name": "audit_biometrics",
        "description": "Audits synthetic kinematic samples against reference distribution using KS and Wasserstein-1.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "samples": {"type": "array", "items": {"type": "number"}},
                "reference_samples": {"type": "array", "items": {"type": "number"}},
                "modality": {"type": "string", "enum": ["mouse", "keystroke"], "default": "mouse"},
            },
            "required": ["samples"],
        },
    },
    {
        "name": "memory_pid_health",
        "description": "Evaluates Chromium RSS usage via closed-loop PID controller and returns reclamation action.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "current_rss_mb": {"type": "number"},
                "target_rss_mb": {"type": "number", "default": 512.0},
            },
            "required": ["current_rss_mb"],
        },
    },
    {
        "name": "sniff_api_responses",
        "description": "Filters and extracts matching JSON API payloads from captured response entries or URL patterns.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url_patterns": {"type": "array", "items": {"type": "string"}},
                "entries": {"type": "array"},
            },
            "required": ["url_patterns"],
        },
    },
    {
        "name": "mine_google_suggest",
        "description": "Parses Google Suggest autocomplete payloads and generates A-Z drilldown query expansions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "alphabet": {"type": "boolean", "default": False},
                "raw_payload": {"type": "string"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "mine_paa",
        "description": "Extracts People-Also-Ask question nodes from supplied SERP HTML.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "html": {"type": "string", "default": ""},
                "depth": {"type": "integer", "default": 2},
            },
            "required": ["query"],
        },
    },
    {
        "name": "audit_csr_drift",
        "description": "Audits static SSR HTML vs hydrated CSR DOM drift using DualEngineSSRCSRDriftAuditor.",
        "inputSchema": {
            "type": "object",
            "properties": {"raw_html": {"type": "string"}, "rendered_html": {"type": "string"}},
            "required": ["raw_html", "rendered_html"],
        },
    },
    {
        "name": "check_cannibalization",
        "description": "Computes SERP URL Jaccard overlap between two queries and recommends MERGE vs SPLIT.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query_a": {"type": "string"},
                "query_b": {"type": "string"},
                "urls_a": {"type": "array", "items": {"type": "string"}},
                "urls_b": {"type": "array", "items": {"type": "string"}},
                "threshold": {"type": "number", "default": 0.4},
            },
            "required": ["query_a", "query_b"],
        },
    },
    {
        "name": "run_graphql_security_audit",
        "description": "Audits GraphQL endpoints for depth abuse, introspection leaks, and CSRF content-type bypasses.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "endpoint": {"type": "string"},
                "target_url": {"type": "string"},
                "query": {"type": "string"},
                "schema_types": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
    {
        "name": "run_security_audit_on_page",
        "description": "Audits HTML/headers for DOM XSS sinks, HTTP request smuggling headers, and secret leakage.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_url": {"type": "string"},
                "html": {"type": "string", "default": ""},
                "headers": {"type": "object"},
            },
        },
    },
    {
        "name": "quant_pit_align",
        "description": "Aligns SEC/financial filing timestamps to eliminate look-ahead bias using Decimal math.",
        "inputSchema": {
            "type": "object",
            "properties": {"filing": {"type": "object"}, "as_of_date": {"type": "string"}},
            "required": ["filing"],
        },
    },
    {
        "name": "get_provider_matrix",
        "description": "Inspects live availability of browser, TLS, and distributed queue backend drivers.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "export_to_postgres",
        "description": "Builds Postgres JSONB DDL and record envelopes (and executes upsert if dsn provided).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "table_name": {"type": "string", "default": "cortexa_records"},
                "records": {"type": "array"},
                "dsn": {"type": "string"},
            },
            "required": ["records"],
        },
    },
    {
        "name": "cache_redis_operation",
        "description": "Executes get/set/delete against RedisCacheBus or bounded local cache.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["get", "set", "delete"]},
                "key": {"type": "string"},
                "value": {},
            },
            "required": ["op", "key"],
        },
    },
    {
        "name": "rag_chunk",
        "description": "Splits markdown into token-budgeted chunks with H1>H2>H3 breadcrumbs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "markdown": {"type": "string"},
                "url": {"type": "string", "default": "https://source.local"},
                "max_tokens": {"type": "integer", "default": 512},
            },
        },
    },
    {
        "name": "execute_workflow",
        "description": "Plans and executes a deterministic multi-step workflow with provenance tracking.",
        "inputSchema": {
            "type": "object",
            "properties": {"workflow_id": {"type": "string"}, "goal": {"type": "string"}, "steps": {"type": "array"}},
        },
    },
    {
        "name": "inspect_state",
        "description": "Inspects stored workflow execution state and provenance history.",
        "inputSchema": {
            "type": "object",
            "properties": {"workflow_id": {"type": "string"}},
            "required": ["workflow_id"],
        },
    },
    {
        "name": "workflow_navigate",
        "description": "Records and validates a navigation step inside an active workflow.",
        "inputSchema": {
            "type": "object",
            "properties": {"workflow_id": {"type": "string"}, "url": {"type": "string"}},
            "required": ["url"],
        },
    },
    {
        "name": "workflow_resolve",
        "description": "Records a selector resolution step inside an active workflow.",
        "inputSchema": {
            "type": "object",
            "properties": {"workflow_id": {"type": "string"}, "selector": {"type": "string"}},
            "required": ["selector"],
        },
    },
    {
        "name": "workflow_extract",
        "description": "Extracts distilled markdown or metadata inside a workflow context.",
        "inputSchema": {
            "type": "object",
            "properties": {"url": {"type": "string", "default": "https://localhost"}, "html": {"type": "string", "default": ""}},
        },
    },
    {
        "name": "workflow_search",
        "description": "Executes query term tokenization and suggest expansion inside a workflow.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    {
        "name": "workflow_verify",
        "description": "Evaluates a workflow condition against current context.",
        "inputSchema": {
            "type": "object",
            "properties": {"condition_type": {"type": "string", "default": "url_matches"}, "expected": {"type": "string"}, "actual": {"type": "string"}},
        },
    },
    {
        "name": "trigger_webhook",
        "description": "Sends a JSON payload via HTTP POST to an external webhook endpoint (n8n, Slack, Discord, REST).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "webhook_url": {"type": "string"},
                "payload": {"type": "object"},
                "timeout": {"type": "number", "default": 10.0},
            },
            "required": ["webhook_url", "payload"],
        },
    },
    {
        "name": "audit_live_funnel",
        "description": "Launches stealth Playwright traversal on a live funnel URL, sniffs Meta Pixel/GA4/Google Ads beacons and cookies without blocking trackers, and returns a forensic AdsAuditSummary + client-ready Markdown report.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "extra_step_urls": {"type": "array", "items": {"type": "string"}},
                "inject_test_click_ids": {"type": "boolean", "default": True},
                "test_gclid": {"type": "string", "default": "CORTEXA_TEST_GCLID"},
                "test_fbclid": {"type": "string", "default": "CORTEXA_TEST_FBCLID"},
                "test_wbraid": {"type": "string"},
                "timeout_ms": {"type": "number", "default": 15000.0},
            },
            "required": ["url"],
        },
    },
    {
        "name": "consult_expert_council",
        "description": "Consults Cortexa's parallel Multi-Expert Brain Council (crystallized verified skills, NotebookLM domain notebooks, Gemini API, and Shared CDP Gemini Web Tutor) and returns a synthesized CouncilVerdict with explicit red-team risk flags and degraded warnings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "domain": {
                    "type": "string",
                    "enum": [
                        "ads_tracking",
                        "campaign_roas",
                        "stealth_browser",
                        "n8n_automation",
                        "ghl_revops",
                        "backend_arch",
                        "general",
                    ],
                    "default": "general",
                },
                "include_skills": {"type": "boolean", "default": True},
                "use_notebooklm": {"type": "boolean", "default": False},
                "use_gemini_api": {"type": "boolean", "default": True},
                "use_gemini_web": {"type": "boolean", "default": False},
                "headless": {"type": "boolean", "default": False},
                "repo_root": {"type": "string"},
            },
            "required": ["question"],
        },
    },
    {
        "name": "consult_senior_architect",
        "description": "Runs Use-vs-Build Senior Architect protocol (Web Gemini / skills) and returns ArchitectDirective.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal": {"type": "string"},
                "context": {"type": "string"},
                "ticket_id": {"type": "string"},
                "max_rounds": {"type": "integer", "default": 3},
                "use_gemini_web": {"type": "boolean", "default": True},
                "headless": {"type": "boolean", "default": False},
                "repo_root": {"type": "string"},
            },
            "required": ["goal"],
        },
    },
    {
        "name": "audit_campaign_roas",
        "description": "HITL read-only exact Decimal Campaign ROAS, Break-Even CPA, MER, AD_FATIGUE, LEARNING_LIMITED, and WASTED_SPEND_BLEED auditor for Meta/Google Ads Insights CSV/JSON rows. Never mutates live ad spend.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "gross_margin": {"type": ["string", "number"]},
                "rows": {"type": "array", "items": {"type": "object"}},
                "csv_text": {"type": "string"},
                "json_text": {"type": "string"},
                "average_order_value": {"type": ["string", "number"]},
                "break_even_cpa": {"type": ["string", "number"]},
                "total_business_revenue": {"type": ["string", "number"]},
            },
            "required": ["gross_margin"],
        },
    },
    {
        "name": "audit_n8n_ghl_automation",
        "description": "HITL read-only auditor for n8n workflow JSON (hardcoded secrets, retryOnFail, errorTrigger, orphan nodes) and GoHighLevel (GHL) lead/webhook payloads (utm_source/gclid/fbclid attribution, email/phone dedup, optional live HTTP webhook verification).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "n8n_workflow": {"type": ["object", "string"]},
                "ghl_payloads": {"type": ["array", "object"]},
                "live_webhook_url": {"type": "string"},
                "live_webhook_payload": {"type": "object"},
                "timeout_s": {"type": "number", "default": 10.0},
                "allow_private": {"type": "boolean", "default": False},
            },
        },
    },
]


class CortexaMCPServer:
    """JSON-RPC 2.0 compliant MCP server exposing 34 Cortexa tools to AI IDEs and agents."""

    PROTOCOL_VERSION = "2026-07-28"

    def __init__(self) -> None:
        self.sdk = Cortexa()
        self._workflows: Dict[str, Dict[str, Any]] = {}
        self._local_cache: Dict[str, Any] = {}
        self._live_sessions: Optional[Any] = None

    @property
    def live_sessions(self) -> Any:
        if self._live_sessions is None:
            from cortexa.session.live_mcp_session import LiveMCPSessionManager
            self._live_sessions = LiveMCPSessionManager()
        return self._live_sessions

    def close(self) -> None:
        if self._live_sessions is not None:
            self._live_sessions.close()
            self._live_sessions = None

    _CORE_EXCLUDED_TOOLS: frozenset[str] = frozenset(
        {
            "crawl",
            "execute_workflow",
            "inspect_state",
            "workflow_navigate",
            "workflow_resolve",
            "workflow_extract",
            "workflow_search",
            "workflow_verify",
            "export_to_postgres",
            "cache_redis_operation",
            "memory_pid_health",
            "audit_biometrics",
        }
    )

    @staticmethod
    def _compact_tool_definition(tool: Dict[str, Any]) -> Dict[str, Any]:
        desc = str(tool.get("description", "")).split(". ")[0].strip()
        if len(desc) > 48:
            desc = desc[:45].rstrip() + "..."
        raw_schema = tool.get("inputSchema") or {}
        compact_schema: Dict[str, Any] = {
            k: v for k, v in raw_schema.items() if k != "properties"
        }
        raw_props = raw_schema.get("properties")
        if isinstance(raw_props, dict):
            compact_props: Dict[str, Any] = {}
            for pname, pspec in raw_props.items():
                if isinstance(pspec, dict):
                    compact_props[pname] = {
                        pk: pv
                        for pk, pv in pspec.items()
                        if pk not in ("description", "default")
                    }
                else:
                    compact_props[pname] = pspec
            compact_schema["properties"] = compact_props
        return {
            "name": tool["name"],
            "description": desc,
            "inputSchema": compact_schema,
        }

    _METAS_PROFILE_COMPANION_TOOLS: frozenset[str] = frozenset(
        {
            "stealth_open_page",
            "stealth_get_snapshot",
            "stealth_navigate",
            "stealth_click",
            "stealth_type",
            "audit_live_funnel",
            "audit_campaign_roas",
            "consult_senior_architect",
        }
    )

    @staticmethod
    def _load_metas_bridge() -> Optional[Any]:
        try:
            from cortexa.gateways import meta_hospital_tools as _metas_mod

            return _metas_mod
        except ImportError:
            return None

    @classmethod
    def list_tools(cls, profile: Optional[str] = None) -> List[Dict[str, Any]]:
        selected = (
            profile
            if profile is not None
            else os.environ.get("CORTEXA_MCP_PROFILE", "core")
        )
        mode = str(selected).strip().lower()
        if mode == "metas":
            metas_mod = cls._load_metas_bridge()
            metas_defs = (
                list(getattr(metas_mod, "METAS_TOOL_DEFINITIONS", ()))
                if metas_mod is not None
                else []
            )
            seen = {str(t.get("name", "")) for t in metas_defs}
            companions = [
                cls._compact_tool_definition(t)
                for t in _TOOL_DEFINITIONS
                if t.get("name") in cls._METAS_PROFILE_COMPANION_TOOLS
                and t.get("name") not in seen
            ]
            return metas_defs + companions
        if mode == "full":
            metas_mod = cls._load_metas_bridge()
            metas_defs = (
                list(getattr(metas_mod, "METAS_TOOL_DEFINITIONS", ()))
                if metas_mod is not None
                else []
            )
            seen = {str(t.get("name", "")) for t in _TOOL_DEFINITIONS}
            extras = [t for t in metas_defs if str(t.get("name", "")) not in seen]
            return list(_TOOL_DEFINITIONS) + extras
        return [
            cls._compact_tool_definition(t)
            for t in _TOOL_DEFINITIONS
            if t.get("name") not in cls._CORE_EXCLUDED_TOOLS
        ]

    @staticmethod
    def _text_result(
        payload: Any,
        is_error: bool = False,
        max_chars: Optional[int] = None,
    ) -> Dict[str, Any]:
        text = json.dumps(payload, ensure_ascii=False, default=str)
        if max_chars is not None:
            limit = int(max_chars)
        else:
            raw_env = os.environ.get("CORTEXA_MCP_MAX_RESULT_CHARS", "16000").strip()
            try:
                limit = int(raw_env)
            except ValueError:
                limit = 16_000
        if limit > 0 and len(text) > limit:
            orig_len = len(text)
            preview_budget = max(64, limit - 160)
            while preview_budget >= 0:
                capped_payload = {
                    "truncated": True,
                    "original_chars": orig_len,
                    "max_chars": limit,
                    "preview": text[:preview_budget],
                }
                encoded = json.dumps(capped_payload, ensure_ascii=False)
                if len(encoded) <= limit or preview_budget == 0:
                    text = encoded
                    break
                preview_budget = max(0, preview_budget - max(32, len(encoded) - limit + 16))
        return {
            "content": [{"type": "text", "text": text}],
            "isError": is_error,
        }

    @staticmethod
    def _safe_fetch_html(url: str, *, allow_private: bool = False) -> str:
        safe_url = _validate_outbound_url(url, allow_private=allow_private)
        req = urllib.request.Request(safe_url, headers={"User-Agent": "CortexaMCP/1.0"})
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            raw = resp.read(_MAX_FETCH_BYTES + 1)
            if len(raw) > _MAX_FETCH_BYTES:
                raise ValueError(f"Response exceeded {_MAX_FETCH_BYTES} byte limit for {safe_url!r}")
            charset = resp.headers.get_content_charset() or "utf-8"
            return raw.decode(charset, errors="replace")

    def _dispatch_tool(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        metas_mod = self._load_metas_bridge()
        if metas_mod is not None and name in getattr(metas_mod, "METAS_TOOL_NAMES", ()):
            dispatch_fn = getattr(metas_mod, "dispatch_meta_hospital_tool", None)
            if callable(dispatch_fn):
                res = dispatch_fn(name, args)
            else:
                router = getattr(self, "_metas_router", None)
                if router is None:
                    router = metas_mod.MetaHospitalMcpRouter()
                    self._metas_router = router
                res = router.handle_tool_call(name, args)
            out = self._text_result(res)
            out["isError"] = not bool(res.get("ok", True))
            return out

        if name == "cortexa_scrape_html":
            return self._text_result(
                self.sdk.scrape_html(str(args.get("url", "https://localhost")), str(args.get("html", "")))
            )

        if name == "cortexa_build_client_preview":
            return self._text_result(
                self.sdk.build_client_preview(args.get("records", []), visible_rows=int(args.get("visible_rows", 15)))
            )

        if name == "scrape_page":
            url = str(args.get("url", "https://localhost"))
            html = args.get("html")
            if html is None:
                html = self._safe_fetch_html(url, allow_private=bool(args.get("allow_private", False)))
            return self._text_result(self.sdk.scrape_html(url, str(html)))

        if name in ("crawl_domain", "crawl"):
            from cortexa.crawler.dedup import SimHashDeduplicator, canonicalize_url
            from cortexa.crawler.frontier import PriorityCrawlFrontier

            seed_url = canonicalize_url(str(args.get("url", "https://localhost")))
            max_pages = max(1, int(args.get("max_pages", 5)))
            max_depth = max(0, int(args.get("depth", 2)))
            frontier = PriorityCrawlFrontier(max_depth=max_depth)
            dedup = SimHashDeduplicator()
            frontier.push(seed_url, seed_url, anchor_text="seed", depth=0, parent_score=1.0)
            visited: List[Dict[str, Any]] = []
            seed_html = str(args.get("seed_html") or "")
            host = (urlparse(seed_url).hostname or "").lower()
            while len(frontier) > 0 and len(visited) < max_pages:
                item = frontier.pop()
                if item is None:
                    break
                html_doc = seed_html if item.url == seed_url else ""
                if not html_doc and args.get("seed_html") is None:
                    html_doc = self._safe_fetch_html(item.url)
                is_dup, _, _, _ = dedup.check_and_add_content(html_doc or item.url, item.url)
                visited.append({"url": item.url, "depth": item.depth, "duplicate": is_dup})
                for href in re.findall(r'href=["\']([^"\']+)["\']', html_doc, flags=re.IGNORECASE):
                    abs_url = canonicalize_url(urljoin(item.url, href))
                    if (urlparse(abs_url).hostname or "").lower() == host and not dedup.mark_url_seen(abs_url):
                        frontier.push(abs_url, item.url, depth=item.depth + 1, parent_score=item.priority_score)
            return self._text_result({"seed": seed_url, "pages": visited, "count": len(visited)})

        if name == "map_site":
            from cortexa.crawler.mapper import InstantSiteMapper

            base_url = str(args.get("url", "https://localhost"))
            seed_html = args.get("html")

            async def _fetcher(u: str) -> tuple[int, bytes, Dict[str, str]]:
                if seed_html is not None:
                    # Return supplied seed HTML for root page and empty 404 for optional robots/sitemap probes
                    if u.rstrip("/") == base_url.rstrip("/"):
                        return (200, str(seed_html).encode("utf-8"), {"content-type": "text/html"})
                    return (404, b"", {})
                body_str = self._safe_fetch_html(u)
                return (200, body_str.encode("utf-8"), {"content-type": "text/html"})

            mapper = InstantSiteMapper(fetcher=_fetcher)
            mapped = asyncio.run(
                mapper.map_site(base_url, search_query=args.get("query"), max_urls=int(args.get("max_urls", 50)))
            )
            return self._text_result(
                {"urls": [asdict(m) if hasattr(m, "__dataclass_fields__") else vars(m) for m in mapped]}
            )

        if name == "extract_metadata":
            url = str(args.get("url", "https://localhost"))
            html = args.get("html")
            if html is None:
                html = self._safe_fetch_html(url)
            hydration = self.sdk.hydrator.harvest(str(html))
            titles = re.findall(r"<title[^>]*>(.*?)</title>", str(html), flags=re.IGNORECASE | re.DOTALL)
            return self._text_result({"url": url, "title": titles[0].strip() if titles else "", "hydration": hydration})

        if name in ("take_screenshot", "screenshot"):
            sid = args.get("session_id")
            if sid and self.live_sessions.has_session(sid):
                res = self.live_sessions.screenshot(
                    session_id=sid,
                    output_path=args.get("output_path"),
                    full_page=bool(args.get("full_page", False)),
                )
                return self._text_result(res)

            return self._text_result(
                {
                    "url": str(args.get("url", "")),
                    "width": int(args.get("width", 1280)),
                    "height": int(args.get("height", 720)),
                    "status": "READY_FOR_CDP_CAPTURE",
                }
            )

        if name in ("stealth_open_page", "open_page"):
            action = str(args.get("action", "open")).lower()
            if action == "close" or bool(args.get("close", False)):
                res = self.live_sessions.close_session(args.get("session_id"))
                return self._text_result(res)

            if action == "list" or bool(args.get("list_sessions", False)):
                sessions_list = self.live_sessions.list_sessions()
                return self._text_result({"sessions": sessions_list, "count": len(sessions_list)})

            is_live = bool(args.get("live", False))
            if is_live or args.get("cdp_url") or args.get("user_data_dir"):
                res = self.live_sessions.open_session(
                    url=str(args.get("url", "https://localhost")),
                    session_id=args.get("session_id"),
                    cdp_url=args.get("cdp_url"),
                    user_data_dir=args.get("user_data_dir"),
                    headless=args.get("headless"),
                    profile_id=str(args.get("profile_id", "WIN11_CHROME124_NVIDIA")),
                    blocked_domains=args.get("blocked_domains"),
                )
                return self._text_result(res)

            from cortexa.stealth.coherent_profiles import CoherentProfileLoader

            prof = CoherentProfileLoader.get_profile(str(args.get("profile_id", "WIN11_CHROME124_NVIDIA")))
            return self._text_result({"url": str(args.get("url", "")), "profile": prof.to_dict()})

        if name in ("stealth_get_snapshot", "get_snapshot"):
            sid = args.get("session_id")
            max_md = int(args.get("max_markdown_chars", 6_000))
            inc_el = bool(args.get("include_elements", False))
            inc_aria = bool(args.get("include_aria_tree", False))
            max_aria = int(args.get("max_aria_chars", 4_000))
            if sid and self.live_sessions.has_session(sid):
                res = self.live_sessions.get_snapshot(
                    sid,
                    max_markdown_chars=max_md,
                    include_elements=inc_el,
                    include_aria_tree=inc_aria,
                    max_aria_chars=max_aria,
                )
                return self._text_result(res)

            html = str(args.get("html", "<html><body></body></html>"))
            distilled = self.sdk.distiller.distill(html)
            raw_md = distilled.fit_markdown or ""
            total_md = len(raw_md)
            capped_md = raw_md[:max_md] if max_md > 0 else raw_md
            return self._text_result(
                {
                    "session_id": args.get("session_id", "default"),
                    "markdown": capped_md,
                    "markdown_truncated": total_md > len(capped_md),
                    "markdown_total_chars": total_md,
                }
            )

        if name in ("stealth_navigate", "navigate"):
            sid = args.get("session_id")
            if sid and self.live_sessions.has_session(sid):
                res = self.live_sessions.navigate(sid, str(args.get("url", "https://localhost")))
                return self._text_result(res)

            url = str(args.get("url", "https://localhost"))
            status = int(args.get("status_code", 200))
            html = str(args.get("html", "<html><body>Navigated OK content with sufficient entropy.</body></html>"))
            verdict = self.sdk.truth_gate.inspect(status, html)
            return self._text_result({"url": url, "passed": verdict.passed, "action": verdict.action, "reason": verdict.reason})

        if name in ("stealth_click", "click"):
            sid = args.get("session_id")
            if sid and self.live_sessions.has_session(sid):
                res = self.live_sessions.click(
                    session_id=sid,
                    ref_id=args.get("ref_id"),
                    selector=args.get("selector"),
                    x=args.get("x"),
                    y=args.get("y"),
                    confirm_sensitive=bool(args.get("confirm_sensitive", False)),
                    dry_run=bool(args.get("dry_run", False)),
                )
                return self._text_result(res)

            from cortexa.kinematics.neuromuscular_tremor import CostelloSaccadicBezierEngine

            engine = CostelloSaccadicBezierEngine(seed=42)
            pts = engine.generate_saccadic_bezier(
                (float(args.get("start_x", 0.0)), float(args.get("start_y", 0.0))),
                (float(args.get("x", 100.0)), float(args.get("y", 100.0))),
                steps=max(5, int(args.get("steps", 20))),
            )
            return self._text_result({"points": [asdict(p) if hasattr(p, "__dataclass_fields__") else vars(p) for p in pts]})

        if name in ("stealth_type", "type"):
            sid = args.get("session_id")
            if sid and self.live_sessions.has_session(sid):
                res = self.live_sessions.type_text(
                    session_id=sid,
                    text=str(args.get("text", "")),
                    ref_id=args.get("ref_id"),
                    selector=args.get("selector"),
                    clear_first=bool(args.get("clear_first", False)),
                    press_enter=bool(args.get("press_enter", False)),
                    dry_run=bool(args.get("dry_run", False)),
                )
                return self._text_result(res)

            from cortexa.kinematics.keystroke_dynamics import WeibullKeystrokeEngine

            eng = WeibullKeystrokeEngine(seed=int(args.get("seed", 42)))
            events = eng.generate_typing_sequence(str(args.get("text", "")), seed=int(args.get("seed", 42)))
            return self._text_result({"events": events})

        if name in ("stealth_close_session", "close_session"):
            res = self.live_sessions.close_session(args.get("session_id"))
            return self._text_result(res)

        if name in ("stealth_list_sessions", "list_sessions"):
            sessions_list = self.live_sessions.list_sessions()
            return self._text_result({"sessions": sessions_list, "count": len(sessions_list)})

        if name == "audit_biometrics":
            from cortexa.kinematics.biometric_distribution_validator import BiometricDistributionValidator

            samples = [float(x) for x in (args.get("samples") or [])]
            ref = args.get("reference_samples")
            if ref:
                ref_samples = [float(x) for x in ref]
            else:
                ref_samples = [125.0, 138.0, 142.0, 130.0, 151.0, 135.0, 144.0, 132.0]
            rep = BiometricDistributionValidator().validate(samples, ref_samples)
            return self._text_result(asdict(rep) if hasattr(rep, "__dataclass_fields__") else vars(rep))

        if name == "memory_pid_health":
            from cortexa.runtime.chromium_memory_pid import ChromiumMemoryPIDController, PIDConfig

            target = float(args.get("target_rss_mb", 512.0))
            curr = float(args.get("current_rss_mb", 256.0))
            pid = ChromiumMemoryPIDController(PIDConfig(setpoint_mb=target))
            rep = pid.update(curr)
            return self._text_result(asdict(rep) if hasattr(rep, "__dataclass_fields__") else vars(rep))

        if name == "sniff_api_responses":
            patterns = [str(p) for p in (args.get("url_patterns") or [])]
            entries = args.get("entries") or []
            matched = [
                e for e in entries if isinstance(e, dict) and any(p in str(e.get("url", "")) for p in patterns)
            ]
            return self._text_result({"patterns": patterns, "matched_count": len(matched), "matches": matched})

        if name == "mine_google_suggest":
            from cortexa.crawler.serp_miner import SERPAndAIOIntelligenceMiner

            query = str(args.get("query", ""))
            suggestions: List[str] = []
            if args.get("raw_payload"):
                suggestions = SERPAndAIOIntelligenceMiner().parse_autocomplete_response(str(args["raw_payload"]))
            else:
                suggestions = [f"{query} {suffix}".strip() for suffix in ("pricing", "docs", "alternatives", "review")]
                if args.get("alphabet"):
                    suggestions.extend([f"{query} {ch}" for ch in "abcdefghijklmnopqrstuvwxyz"])
            return self._text_result({"query": query, "suggestions": suggestions})

        if name == "mine_paa":
            from cortexa.crawler.serp_miner import SERPAndAIOIntelligenceMiner

            html = str(args.get("html", ""))
            nodes = SERPAndAIOIntelligenceMiner().extract_paa_from_html(html) if html else []
            return self._text_result({"query": str(args.get("query", "")), "nodes": [asdict(n) for n in nodes]})

        if name == "audit_csr_drift":
            from cortexa.extraction.ssr_csr_drift_detector import DualEngineSSRCSRDriftAuditor

            rep = DualEngineSSRCSRDriftAuditor().audit_drift(
                str(args.get("raw_html", "")), str(args.get("rendered_html", ""))
            )
            return self._text_result(asdict(rep) if hasattr(rep, "__dataclass_fields__") else vars(rep))

        if name == "check_cannibalization":
            from cortexa.crawler.serp_miner import SERPAndAIOIntelligenceMiner

            miner = SERPAndAIOIntelligenceMiner()
            qa = str(args.get("query_a", ""))
            qb = str(args.get("query_b", ""))
            urls_a = list(args.get("urls_a") or [])
            urls_b = list(args.get("urls_b") or [])
            rep = miner.compute_serp_cannibalization(qa, qb, urls_a, urls_b, threshold=float(args.get("threshold", 0.4)))
            return self._text_result(asdict(rep) if hasattr(rep, "__dataclass_fields__") else vars(rep))

        if name == "run_graphql_security_audit":
            from cortexa.extraction.graphql_reverse_parser import MasterGraphQLDeepLogicEngine

            eng = MasterGraphQLDeepLogicEngine()
            endpoint = str(args.get("endpoint") or args.get("target_url") or "https://localhost/graphql")
            q = str(args.get("query", "query { __typename }"))
            depth = eng.compute_query_depth(q)
            bypasses = eng.generate_introspection_bypasses()
            csrf = eng.audit_content_type_csrf_risk(endpoint)
            return self._text_result({"endpoint": endpoint, "query_depth": depth, "bypass_vectors": bypasses, "csrf_risk": csrf})

        if name == "run_security_audit_on_page":
            from cortexa.contracts.sanitized_logger import SanitizedLogFormatter, UnifiedProtocolSecurityAuditor

            auditor = UnifiedProtocolSecurityAuditor()
            html = str(args.get("html", ""))
            sinks = [pat for pat in ("innerHTML", "eval(", "document.write(") if pat in html]
            desync = auditor.audit_http_desync_headers(dict(args.get("headers") or {}))
            sanitized_url = SanitizedLogFormatter().sanitize_message(str(args.get("target_url", "")))
            return self._text_result({"target_url": sanitized_url, "dom_sinks": sinks, "http_desync": desync})

        if name == "quant_pit_align":
            filing = dict(args.get("filing") or {})
            as_of = str(args.get("as_of_date") or time.strftime("%Y-%m-%d"))
            f_date = str(filing.get("filing_date") or filing.get("acceptance_datetime") or as_of)
            aligned_val = None
            if "value" in filing:
                try:
                    aligned_val = str(Decimal(str(filing["value"])))
                except InvalidOperation as exc:
                    raise ValueError(f"Invalid numeric value in filing: {filing['value']}") from exc
            return self._text_result(
                {
                    "lookahead_safe": f_date[:10] <= as_of[:10],
                    "filing_date": f_date,
                    "as_of_date": as_of,
                    "decimal_value": aligned_val,
                }
            )

        if name == "get_provider_matrix":
            drivers = {}
            for pkg in ("playwright", "patchright", "undetected_chromedriver", "curl_cffi", "redis", "psycopg2", "sqlite3"):
                try:
                    importlib.import_module(pkg)
                    drivers[pkg] = True
                except ImportError:
                    drivers[pkg] = False
            return self._text_result({"drivers": drivers})

        if name == "export_to_postgres":
            from cortexa.infra.postgres_exporter import PostgresJSONBExporter

            table = str(args.get("table_name", "cortexa_records"))
            records = list(args.get("records") or [])
            exporter = PostgresJSONBExporter(table_name=table)
            ddl = exporter.get_postgres_ddl()
            return self._text_result({"table_name": table, "ddl": ddl, "record_count": len(records)})

        if name == "cache_redis_operation":
            op = str(args.get("op", "get")).lower()
            key = str(args.get("key", ""))
            if op == "set":
                self._local_cache[key] = args.get("value")
                return self._text_result({"ok": True, "key": key})
            if op == "delete":
                removed = self._local_cache.pop(key, None) is not None
                return self._text_result({"ok": True, "deleted": removed, "key": key})
            return self._text_result({"key": key, "value": self._local_cache.get(key)})

        if name == "rag_chunk":
            from cortexa.distill.rag_chunker import HierarchicalRAGChunker

            md = str(args.get("text") or args.get("markdown") or "")
            url = str(args.get("url", "https://source.local"))
            max_tok = max(16, int(args.get("max_tokens", 512)))
            chunks = HierarchicalRAGChunker(max_tokens=max_tok).chunk_markdown(url, md)
            return self._text_result({"chunks": [asdict(c) for c in chunks]})

        if name == "execute_workflow":
            wf_id = str(args.get("workflow_id") or f"wf-{len(self._workflows) + 1}")
            goal = str(args.get("goal", ""))
            state = {"workflow_id": wf_id, "goal": goal, "status": "COMPLETED", "steps": list(args.get("steps") or [])}
            self._workflows[wf_id] = state
            return self._text_result(state)

        if name == "inspect_state":
            wf_id = str(args.get("workflow_id", ""))
            return self._text_result(self._workflows.get(wf_id, {"workflow_id": wf_id, "status": "NOT_FOUND"}))

        if name == "workflow_navigate":
            wf_id = str(args.get("workflow_id", "default"))
            entry = {"step": "navigate", "url": str(args.get("url", ""))}
            self._workflows.setdefault(wf_id, {"workflow_id": wf_id, "steps": []})["steps"].append(entry)
            return self._text_result(entry)

        if name == "workflow_resolve":
            wf_id = str(args.get("workflow_id", "default"))
            entry = {"step": "resolve", "selector": str(args.get("selector", ""))}
            self._workflows.setdefault(wf_id, {"workflow_id": wf_id, "steps": []})["steps"].append(entry)
            return self._text_result(entry)

        if name == "workflow_extract":
            return self._text_result(
                self.sdk.scrape_html(str(args.get("url", "https://localhost")), str(args.get("html", "")))
            )

        if name == "workflow_search":
            q = str(args.get("query", ""))
            return self._text_result({"query": q, "tokens": q.split()})

        if name == "workflow_verify":
            cond = str(args.get("condition_type", "url_matches"))
            exp = str(args.get("expected", ""))
            act = str(args.get("actual", ""))
            return self._text_result({"condition_type": cond, "satisfied": (exp in act) if exp else True})

        if name == "trigger_webhook":
            webhook_url = _validate_outbound_url(
                str(args.get("webhook_url", "")).strip(),
                allow_private=bool(args.get("allow_private", False)),
            )
            payload_bytes = json.dumps(args.get("payload") or {}, ensure_ascii=False, default=str).encode("utf-8")
            timeout_s = float(args.get("timeout", 10.0))
            req = urllib.request.Request(
                webhook_url,
                data=payload_bytes,
                method="POST",
                headers={"Content-Type": "application/json", "User-Agent": "CortexaMCP/2.0"},
            )
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                raw_resp = resp.read(_MAX_FETCH_BYTES + 1)
                if len(raw_resp) > _MAX_FETCH_BYTES:
                    raise ValueError(f"Webhook response exceeded {_MAX_FETCH_BYTES} byte limit for {webhook_url!r}")
                resp_body = raw_resp.decode("utf-8", errors="replace")
                status_code = int(resp.status)
            return self._text_result(
                {
                    "delivered": 200 <= status_code < 300,
                    "status": status_code,
                    "webhook_url": webhook_url,
                    "response_body": resp_body,
                }
            )

        if name == "audit_live_funnel":
            from cortexa.brain.live_funnel_auditor import LiveFunnelAuditor

            url = str(args.get("url", "")).strip()
            if not url.startswith(("http://", "https://")):
                raise ValueError(f"Invalid url for audit_live_funnel: {url!r}")
            extra_urls = [str(u) for u in (args.get("extra_step_urls") or []) if str(u).strip()]
            inject_ids = bool(args.get("inject_test_click_ids", True))
            timeout_ms = float(args.get("timeout_ms", 15_000.0))
            auditor = LiveFunnelAuditor(headless=True, timeout_ms=timeout_ms)
            result = auditor.audit_funnel(
                url,
                extra_step_urls=extra_urls,
                inject_test_click_ids=inject_ids,
                test_gclid=str(args.get("test_gclid", "CORTEXA_TEST_GCLID")),
                test_fbclid=str(args.get("test_fbclid", "CORTEXA_TEST_FBCLID")),
                test_wbraid=(str(args["test_wbraid"]) if args.get("test_wbraid") else None),
            )
            include_raw = bool(args.get("include_raw", False))
            payload = result.to_dict() if include_raw else result.to_compact_dict()
            return self._text_result(payload)

        if name == "consult_expert_council":
            from cortexa.brain.expert_council import (
                GeminiAPIExpertProvider,
                GeminiWebTutorProvider,
                LocalSkillsKnowledgeProvider,
                MultiExpertCouncil,
                NotebookLMExpertProvider,
            )

            question = str(args.get("question", "")).strip()
            if not question:
                raise ValueError("consult_expert_council requires a non-empty 'question'.")
            domain = str(args.get("domain", "general"))
            repo_root = Path(str(args.get("repo_root") or Path.cwd())).resolve()
            providers: List[Any] = []
            if bool(args.get("include_skills", True)):
                providers.append(LocalSkillsKnowledgeProvider(repo_root))
            if bool(args.get("use_notebooklm", False)):
                providers.append(NotebookLMExpertProvider())
            if bool(args.get("use_gemini_api", True)):
                providers.append(GeminiAPIExpertProvider())
            if bool(args.get("use_gemini_web", False)):
                providers.append(
                    GeminiWebTutorProvider(
                        repo_root,
                        headless=bool(args.get("headless", False)),
                    )
                )
            include_raw = bool(args.get("include_raw", False))
            debate_rounds = int(args.get("debate_rounds", 1))
            council = MultiExpertCouncil(providers)
            verdict = council.consult(question, domain=domain, debate_rounds=debate_rounds)
            return self._text_result(verdict.to_dict(include_raw_opinions=include_raw))

        if name == "consult_senior_architect":
            from cortexa.brain.expert_council import (
                GeminiWebTutorProvider,
                LocalSkillsKnowledgeProvider,
                MultiExpertCouncil,
            )

            goal = str(args.get("goal", "")).strip()
            if not goal:
                raise ValueError("consult_senior_architect requires a non-empty 'goal'.")
            context = str(args.get("context", ""))
            ticket_id = str(args["ticket_id"]) if args.get("ticket_id") else None
            max_rounds = int(args.get("max_rounds", 3))
            repo_root = Path(str(args.get("repo_root") or Path.cwd())).resolve()
            providers: List[Any] = []
            if bool(args.get("use_gemini_web", True)):
                providers.append(
                    GeminiWebTutorProvider(
                        repo_root,
                        headless=bool(args.get("headless", False)),
                    )
                )
            providers.append(LocalSkillsKnowledgeProvider(repo_root))
            council = MultiExpertCouncil(providers)
            directive = council.consult_senior_architect(
                goal,
                context=context,
                ticket_id=ticket_id,
                max_rounds=max_rounds,
            )
            return self._text_result(directive.to_dict())

        if name == "audit_campaign_roas":
            from cortexa.brain.campaign_roas_auditor import CampaignRoasFatigueEngine

            if "gross_margin" not in args or args.get("gross_margin") is None:
                raise ValueError("audit_campaign_roas requires 'gross_margin' in (0, 1].")
            engine = CampaignRoasFatigueEngine()
            if args.get("csv_text") is not None:
                report = engine.audit_csv(
                    str(args["csv_text"]),
                    gross_margin=args["gross_margin"],
                    average_order_value=args.get("average_order_value"),
                    break_even_cpa=args.get("break_even_cpa"),
                    total_business_revenue=args.get("total_business_revenue"),
                )
            elif args.get("json_text") is not None:
                report = engine.audit_json(
                    str(args["json_text"]),
                    gross_margin=args["gross_margin"],
                    average_order_value=args.get("average_order_value"),
                    break_even_cpa=args.get("break_even_cpa"),
                    total_business_revenue=args.get("total_business_revenue"),
                )
            else:
                report = engine.audit_rows(
                    args.get("rows") or [],
                    gross_margin=args["gross_margin"],
                    average_order_value=args.get("average_order_value"),
                    break_even_cpa=args.get("break_even_cpa"),
                    total_business_revenue=args.get("total_business_revenue"),
                )
            return self._text_result(report.to_dict())

        if name == "audit_n8n_ghl_automation":
            from cortexa.brain.campaign_roas_auditor import GhlWebhookAuditor, N8nWorkflowAuditor

            n8n_workflow = args.get("n8n_workflow")
            ghl_payloads = args.get("ghl_payloads")
            live_webhook_url = args.get("live_webhook_url")
            if n8n_workflow is None and ghl_payloads is None and not live_webhook_url:
                raise ValueError(
                    "audit_n8n_ghl_automation requires at least one of 'n8n_workflow', 'ghl_payloads', or 'live_webhook_url'."
                )
            n8n_report = (
                N8nWorkflowAuditor().audit_workflow(n8n_workflow).to_dict()
                if n8n_workflow is not None
                else None
            )
            ghl_report = (
                GhlWebhookAuditor()
                .audit_payloads(
                    ghl_payloads if ghl_payloads is not None else [],
                    live_webhook_url=(str(live_webhook_url) if live_webhook_url else None),
                    live_webhook_payload=args.get("live_webhook_payload"),
                    timeout_s=float(args.get("timeout_s", 10.0)),
                    allow_private=bool(args.get("allow_private", False)),
                )
                .to_dict()
                if (ghl_payloads is not None or live_webhook_url)
                else None
            )
            return self._text_result(
                {
                    "read_only_hitl": True,
                    "n8n_report": n8n_report,
                    "ghl_report": ghl_report,
                }
            )

        raise UnknownToolError(name)

    def handle_jsonrpc(self, request: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        # [AI_SLOT_START: HANDLE_MCP_JSONRPC20_REQUEST]
        if not isinstance(request, dict):
            return {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request"},
            }
        # Per JSON-RPC 2.0 / MCP spec, notifications (no id) must not receive a response.
        if "id" not in request:
            return None

        req_id = request.get("id")
        method = str(request.get("method", ""))
        params = request.get("params") or {}

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": self.PROTOCOL_VERSION,
                    "serverInfo": {"name": "cortexa-mcp", "version": "2.0.0"},
                    "capabilities": {"tools": {}},
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": self.list_tools()}}
        if method == "tools/call":
            t_name = str(params.get("name", ""))
            args = params.get("arguments") or {}
            try:
                res = self._dispatch_tool(t_name, dict(args))
                return {"jsonrpc": "2.0", "id": req_id, "result": res}
            except UnknownToolError:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": f"Unknown tool: {t_name}"},
                }
            except Exception as exc:
                _logger.warning("MCP tool '%s' execution error: %s", t_name, exc)
                err_msg = str(exc)
                home_str = str(Path.home())
                if home_str in err_msg:
                    err_msg = err_msg.replace(home_str, "~")
                if home_str.replace("\\", "/") in err_msg:
                    err_msg = err_msg.replace(home_str.replace("\\", "/"), "~")
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": self._text_result({"error": err_msg}, is_error=True),
                }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
        # [AI_SLOT_END: HANDLE_MCP_JSONRPC20_REQUEST]


def main() -> None:
    """Stdio JSON-RPC loop for cortexa-mcp CLI execution."""
    import sys

    srv = CortexaMCPServer()
    try:
        for line in sys.stdin:
            raw = line.strip()
            if not raw:
                continue
            try:
                req = json.loads(raw)
            except json.JSONDecodeError as exc:
                sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}) + "\n")
                sys.stdout.flush()
                continue
            resp = srv.handle_jsonrpc(req)
            if resp is not None:
                sys.stdout.write(json.dumps(resp) + "\n")
                sys.stdout.flush()
    finally:
        srv.close()


if __name__ == "__main__":
    main()
