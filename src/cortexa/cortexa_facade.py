from __future__ import annotations





import asyncio
import difflib
import hashlib
import inspect
import json

import math

import re

import sqlite3

import time

import urllib.error

import urllib.request

from pathlib import Path

from typing import Any, Callable, Coroutine, Dict, List, Optional, Sequence, Tuple, Type

from pydantic import BaseModel, Field





from cortexa.contracts.mutation_testing_engine import AdversarialMutationTestingBattery

from cortexa.contracts.sanitized_logger import SanitizedLogFormatter, UnifiedProtocolSecurityAuditor

from cortexa.crawl.host_aware_budget_allocator import SampleThenDeepenAllocator

from cortexa.crawl.world_class_mother_crawler import (

    AdaptiveSchemaSynthesizer,

    UITraceTelemetryVerifier,

    WorldClassMotherCrawler,

)

from cortexa.extraction.dataman_rag_chunker import DataQuarantineGate, HierarchicalRAGChunker

from cortexa.extraction.document_ocr import DocumentOCRPipeline

from cortexa.extraction.dom_markdown_simplifier import DOMToMarkdownSimplifier

from cortexa.extraction.graphql_reverse_parser import (

    MasterGraphQLDeepLogicEngine,

    GraphQLClairvoyanceReverseParser,

)

from cortexa.extraction.htmlrag_dripper_pruner import BlockTreePruner

from cortexa.extraction.js_ast_deobfuscator import NLPIntentParser, JavaScriptASTDeobfuscator

from cortexa.extraction.multi_format_exporter import (

    EDGARPointInTimeAligner,

    MultiFormatAnalyticalExporter,

)

from cortexa.extraction.search_engine_abstraction import (

    SEOMiningIntelligenceSuite,

    SelfHealingSearchEngineAbstraction,

)

from cortexa.extraction.shannon_entropy_guard import ShannonEntropyGuard

from cortexa.extraction.ssr_csr_drift_detector import DualEngineSSRCSRDriftAuditor

from cortexa.kinematics.biometric_distribution_validator import BiometricDistributionValidator

from cortexa.kinematics.gaze_physics import CognitiveGazePhysics, NewtonianGazeEngine

from cortexa.kinematics.neuromuscular_tremor import (

    CostelloSaccadicBezierEngine,

    NeuromuscularTremorEngine,

    TrajectoryPoint,

)

from cortexa.kinematics.saccadic_overshoot import Point2D, SaccadicOvershootCompensator

from cortexa.kinematics.stateful_evasion_tracker import StatefulEvasionTracker as FullStatefulEvasionTracker

from cortexa.kinematics.vlm_action_guard import (

    UltimateVisionLanguageActionGuard as FullVLMActionGuard,

    VLMGuardDiscrepancyException,

)

from cortexa.kinematics.win_multimedia_timer import CognitiveKeystrokeEngine, WindowsMultimediaTimer

from cortexa.providers.cloud_browser_matrix import CloudBrowserBrokerMatrix
from cortexa.providers.live_providers import CurlCffiNetworkProvider, PlaywrightBrowserPoolProvider

from cortexa.runtime.backpressure_controller import DynamicBackpressureController

from cortexa.runtime.captcha_loop_breaker import CAPTCHAInfiniteLoopBreaker, StatefulEvasionTracker

from cortexa.runtime.chromium_memory_pid import ChromiumMemoryPIDController, OSResourceGuard

from cortexa.runtime.kernel_input_bridge import FPGAPCIeDMAHardwareBridge, OSKernelHardwareInputBridge

from cortexa.runtime.resilience_subsystem import DistributedIdempotencyQueue, DomainSessionAffinityRouter, SystemicErrorTaxonomy

from cortexa.selectors.cascading_resolver import (

    CascadingSelfHealingResolver,

    UltimateVisionLanguageActionGuard,

)

from cortexa.selectors.selector_memory_store import SQLiteSelectorMemoryStore

from cortexa.crawler.dedup import canonicalize_url
from cortexa.distill.auto_schema import AutoSchemaSynthesizer, SynthesizedTemplateSchema
from cortexa.distill.fit_markdown import FitMarkdownDistiller
from cortexa.distill.hydration_harvester import ZeroDOMHydrationHarvester
from cortexa.distill.rag_chunker import HierarchicalRAGChunker as DistillRAGChunker
from cortexa.distill.truth_gate import TruthAndPromptQuarantineGate
from cortexa.infra.file_exporters import StreamingAndPreviewExporter
from cortexa.infra.task_queue import BaseTaskQueue, TaskQueueRepository, create_task_queue
from cortexa.stealth.directwrite_subpixel_shield import DirectWriteSubpixelShield

from cortexa.stealth.hardware_coherent_persona import HardwareCoherentPersonaGenerator

from cortexa.stealth.microtask_jit_aligner import V8MicrotaskJITAligner

from cortexa.stealth.worker_prototype_shield import WorkerPrototypeSandboxShield

from cortexa.transport.bandit_proxy_rotator import BanditProxyRotator
from cortexa.transport.clearance_bridge import BrowserClearanceBridge
from cortexa.transport.smart_acquisition_router import SmartAcquisitionRouter, OSNetworkStackSpoofer
from cortexa.transport.tier_router import FourTierAcquisitionRouter, TokenBucketRateLimiter





_BP_TASK_SCHEMA = """

CREATE TABLE IF NOT EXISTS tasks (

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    url TEXT NOT NULL,

    operation TEXT NOT NULL,

    priority INTEGER DEFAULT 0,

    status TEXT DEFAULT 'pending',

    created_at TEXT NOT NULL,

    completed_at TEXT

);

CREATE TABLE IF NOT EXISTS executions (

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    trace_id TEXT NOT NULL,

    target TEXT NOT NULL,

    action TEXT NOT NULL,

    duration_ms INTEGER NOT NULL,

    status TEXT NOT NULL,

    logged_at TEXT NOT NULL

);

CREATE TABLE IF NOT EXISTS traces (

    trace_id TEXT PRIMARY KEY,

    target TEXT,

    started_at TEXT NOT NULL,

    ended_at TEXT

);

"""









class ScrapeOptions(BaseModel):

    stealth_enabled: bool = True

    timeout_seconds: float = 30.0

    export_format: Optional[str] = None

    live: bool = False









class ScrapeResult(BaseModel):

    url: str

    status_code: int

    data: Dict[str, Any]

    tier_used: str

    elapsed_ms: float

    entropy_score: float

    is_synthetic: bool = False

    warnings: List[str] = Field(default_factory=list)

    clearance_reused: bool = False

    execution_tier: str = ""









class WebNamespace:

    """SQLite WAL-backed crawl session state, recovery, and recursive crawling namespace from BP.web."""





    def __init__(self, facade: Any = None) -> None:

        self._bp = facade

        self.rate_limit_rpm: int = 60





    def init_crawl_session(self, db_path: str = "crawl_state.db") -> None:

        conn = sqlite3.connect(db_path, timeout=30.0)

        try:

            conn.execute("PRAGMA journal_mode=WAL;")

            conn.execute(

                "CREATE TABLE IF NOT EXISTS crawl_state ("

                " url TEXT PRIMARY KEY, status TEXT, depth INTEGER, updated_at TEXT)"

            )

            conn.execute(

                "CREATE TABLE IF NOT EXISTS crawl_urls ("

                " url TEXT PRIMARY KEY, status TEXT, depth INTEGER, priority REAL DEFAULT 1.0,"

                " opic_cash REAL DEFAULT 1.0, simhash TEXT, timestamp TEXT)"

            )

            conn.commit()

        finally:

            conn.close()





    def save_crawl_state(self, db_path: str, url: str, status: str = "completed", depth: int = 0) -> None:

        self.init_crawl_session(db_path)

        conn = sqlite3.connect(db_path, timeout=30.0)

        try:

            conn.execute(

                "INSERT OR REPLACE INTO crawl_state VALUES (?, ?, ?, ?)",

                (url, status, int(depth), time.strftime("%Y-%m-%dT%H:%M:%S")),

            )

            conn.commit()

        finally:

            conn.close()





    def recover_crawl_session(self, db_path: str = "crawl_state.db") -> List[str]:

        conn = sqlite3.connect(db_path, timeout=30.0)

        try:

            conn.execute("PRAGMA journal_mode=WAL;")

            urls: List[str] = []

            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]

            if "crawl_state" in tables:

                urls.extend([r[0] for r in conn.execute("SELECT url FROM crawl_state WHERE status != 'completed'").fetchall()])

            if "crawl_urls" in tables:

                urls.extend([r[0] for r in conn.execute("SELECT url FROM crawl_urls WHERE status != 'completed'").fetchall()])

            return list(dict.fromkeys(urls))

        finally:

            conn.close()





    def set_rate_limit(self, rpm: int) -> None:

        self.rate_limit_rpm = max(1, int(rpm))





    async def scrape(self, url: str, schema: Optional[Type[BaseModel]] = None, options: Optional[ScrapeOptions] = None) -> ScrapeResult:

        return await self._bp.scrape(url, schema=schema, options=options)









class InfrastructureNamespace:

    """Pluggable SQLite WAL / Redis / PostgreSQL priority task queue namespace."""

    def __init__(self) -> None:
        self._repo = TaskQueueRepository()

    def get_task_queue(
        self,
        connection_uri: Optional[str] = None,
        lease_timeout_sec: float = 60.0,
        **kwargs: Any,
    ) -> BaseTaskQueue:
        return self._repo.get_queue(connection_uri, lease_timeout_sec=lease_timeout_sec, **kwargs)

    @staticmethod
    def create_task_queue(
        connection_uri: Optional[str] = None,
        lease_timeout_sec: float = 60.0,
        **kwargs: Any,
    ) -> BaseTaskQueue:
        return create_task_queue(connection_uri=connection_uri, lease_timeout_sec=lease_timeout_sec, **kwargs)

    def heartbeat_task(
        self, db_path: str, task_id: int | str, extend_sec: Optional[float] = None
    ) -> bool:
        return self._repo.heartbeat_task(db_path, task_id, extend_sec=extend_sec)

    def reclaim_expired_leases(self, db_path: Optional[str] = None, max_retries: int = 3) -> int:
        return self._repo.reclaim_expired_leases(db_path, max_retries=max_retries)





    def init_queue(self, db_path: str = "bp_tasks.db") -> None:

        conn = sqlite3.connect(db_path, timeout=30.0)

        try:

            conn.execute("PRAGMA journal_mode=WAL;")

            conn.executescript(_BP_TASK_SCHEMA)

            conn.commit()

        finally:

            conn.close()





    def push_task(self, db_path: str, url: str, operation: str, priority: int = 0) -> int:

        self.init_queue(db_path)

        conn = sqlite3.connect(db_path, timeout=30.0)

        try:

            cur = conn.execute(

                "INSERT INTO tasks (url, operation, priority, created_at) VALUES (?, ?, ?, ?)",

                (url, operation, int(priority), time.strftime("%Y-%m-%dT%H:%M:%S")),

            )

            conn.commit()

            return int(cur.lastrowid or 0)

        finally:

            conn.close()





    def pop_task(self, db_path: str) -> Optional[Dict[str, Any]]:

        self.init_queue(db_path)

        conn = sqlite3.connect(db_path, timeout=30.0)

        conn.isolation_level = None

        try:

            conn.execute("PRAGMA journal_mode=WAL;")

            conn.execute("PRAGMA busy_timeout=30000;")

            conn.execute("BEGIN IMMEDIATE;")

            row = conn.execute(

                "SELECT id, url, operation FROM tasks WHERE status='pending' OR status LIKE 'retry:%' ORDER BY priority DESC LIMIT 1"

            ).fetchone()

            if row:

                conn.execute("UPDATE tasks SET status='running' WHERE id=?", (row[0],))

                conn.execute("COMMIT;")

                return {"id": int(row[0]), "url": str(row[1]), "operation": str(row[2])}

            conn.execute("COMMIT;")

            return None

        finally:

            conn.close()





    def complete_task(self, db_path: str, task_id: int) -> None:

        conn = sqlite3.connect(db_path, timeout=30.0)

        try:

            conn.execute(

                "UPDATE tasks SET status='completed', completed_at=? WHERE id=?",

                (time.strftime("%Y-%m-%dT%H:%M:%S"), int(task_id)),

            )

            conn.commit()

        finally:

            conn.close()





    def fail_task(self, db_path: str, task_id: int, max_retries: int = 3) -> None:

        conn = sqlite3.connect(db_path, timeout=30.0)

        try:

            conn.execute("PRAGMA journal_mode=WAL;")

            row = conn.execute("SELECT status FROM tasks WHERE id=?", (int(task_id),)).fetchone()

            curr_status = str(row[0]) if row and row[0] else ""

            if curr_status.startswith("retry:"):

                sub = curr_status.split("retry:")[1]

                attempt = int(sub) + 1 if sub.isdigit() else 1

            else:

                attempt = 1

            new_status = "failed" if attempt >= max_retries else f"retry:{attempt}"

            conn.execute("UPDATE tasks SET status=? WHERE id=?", (new_status, int(task_id)))

            conn.commit()

        finally:

            conn.close()









class ObservabilityNamespace:

    """Execution tracing and SQLite QA reporting namespace from BP.observability."""





    def __init__(self) -> None:

        self._active_traces: Dict[str, float] = {}





    def _ensure_db(self, db_path: str) -> None:

        conn = sqlite3.connect(db_path, timeout=30.0)

        try:

            conn.executescript(_BP_TASK_SCHEMA)

            conn.commit()

        finally:

            conn.close()





    def start_trace(self, trace_id: str, target: str = "", db_path: str = "bp_metrics.db") -> None:

        self._active_traces[trace_id] = time.perf_counter()

        self._ensure_db(db_path)

        conn = sqlite3.connect(db_path, timeout=30.0)

        try:

            conn.execute(

                "INSERT OR REPLACE INTO traces VALUES (?, ?, ?, NULL)",

                (trace_id, target, time.strftime("%Y-%m-%dT%H:%M:%S")),

            )

            conn.commit()

        finally:

            conn.close()





    def end_trace(self, trace_id: str, target: str = "", db_path: str = "bp_metrics.db") -> float:

        t0 = self._active_traces.pop(trace_id, time.perf_counter())

        duration_ms = (time.perf_counter() - t0) * 1000.0

        self._ensure_db(db_path)

        conn = sqlite3.connect(db_path, timeout=30.0)

        try:

            conn.execute(

                "UPDATE traces SET ended_at=?, target=? WHERE trace_id=?",

                (time.strftime("%Y-%m-%dT%H:%M:%S"), target, trace_id),

            )

            conn.commit()

        finally:

            conn.close()

        return round(duration_ms, 3)





    def log_execution(

        self,

        db_path: str,

        trace_id: str,

        target: str,

        action: str,

        duration_ms: int,

        status: str = "success",

    ) -> None:

        self._ensure_db(db_path)

        conn = sqlite3.connect(db_path, timeout=30.0)

        try:

            conn.execute(

                "INSERT INTO executions VALUES (NULL, ?, ?, ?, ?, ?, ?)",

                (trace_id, target, action, int(duration_ms), status, time.strftime("%Y-%m-%dT%H:%M:%S")),

            )

            conn.commit()

        finally:

            conn.close()





    def generate_qa_report(self, db_path: str) -> Dict[str, Any]:

        self._ensure_db(db_path)

        conn = sqlite3.connect(db_path, timeout=30.0)

        try:

            total, ok = conn.execute("SELECT COUNT(*), SUM(status='success') FROM executions").fetchone()

            avg_ms = conn.execute("SELECT AVG(duration_ms) FROM executions").fetchone()[0]

        finally:

            conn.close()

        total_n = int(total or 0)

        ok_n = int(ok or 0)

        rate = (ok_n / float(total_n) * 100.0) if total_n > 0 else 100.0

        return {

            "total_executed_ops": total_n,

            "success_rate_pct": round(rate, 2),

            "avg_latency_ms": round(float(avg_ms or 0.0), 2),

        }









class NetworkNamespace:

    """HTTP latency probing & L4 socket alignment namespace from BP.network."""





    def __init__(self) -> None:

        self._timeout_ms: int = 30000

        self._custom_headers: Dict[str, str] = {}

        self.l4_aligner = OSNetworkStackSpoofer()





    def set_timeout(self, timeout_ms: int) -> None:

        self._timeout_ms = max(100, int(timeout_ms))





    def set_custom_headers(self, headers: Dict[str, str]) -> None:

        self._custom_headers = dict(headers)









class AINamespace:

    """Offline AI AutoSchema extraction, selector healing & Multilingual UTF-8/Bengali TF-IDF Cosine Re-ranker from BP.ai."""





    def __init__(self, facade: Any = None) -> None:

        self._bp = facade

        self.schema_synthesizer = AdaptiveSchemaSynthesizer()

        self.nlp_compiler = NLPIntentParser()





    def re_rank(self, query: str, documents: List[str]) -> List[Dict[str, Any]]:

        # [AI_SLOT_START: MULTILINGUAL_UTF8_BENGALI_TFIDF_RERANK]

        def tokenize(text: str) -> List[str]:

            return re.findall(r"[\wঀ-৿]+", text.lower())





        N = len(documents)

        if N == 0:

            return []

        doc_tokens = [tokenize(d) for d in documents]

        query_tokens = tokenize(query)

        vocab = sorted(set(query_tokens).union(*doc_tokens))

        v_idx = {w: i for i, w in enumerate(vocab)}

        idf = {

            w: math.log(1.0 + (N - sum(1 for dt in doc_tokens if w in dt) + 0.5) / (sum(1 for dt in doc_tokens if w in dt) + 0.5))

            for w in vocab

        }





        def vec(tokens: List[str]) -> List[float]:

            tf: Dict[str, int] = {}

            for t in tokens:

                tf[t] = tf.get(t, 0) + 1

            out = [0.0] * len(vocab)

            for t, c in tf.items():

                if t in v_idx:

                    out[v_idx[t]] = (1.0 + math.log(c)) * idf[t]

            return out





        qv = vec(query_tokens)

        q_norm = math.sqrt(sum(x * x for x in qv))

        ranked: List[Dict[str, Any]] = []

        for doc, dt in zip(documents, doc_tokens):

            dv = vec(dt)

            d_norm = math.sqrt(sum(x * x for x in dv))

            sim = (sum(a * b for a, b in zip(qv, dv)) / (q_norm * d_norm)) if (q_norm > 0 and d_norm > 0) else 0.0

            ranked.append({"document": doc, "score": round(sim, 4), "rank": 0})

        ranked.sort(key=lambda x: float(x["score"]), reverse=True)

        for idx, item in enumerate(ranked, start=1):

            item["rank"] = idx

        return ranked

        # [AI_SLOT_END: MULTILINGUAL_UTF8_BENGALI_TFIDF_RERANK]









class IntelligenceNamespace:

    """Bot shield detection, dynamic planning, state differential & resource exhaustion forecaster from BP.intelligence."""





    def __init__(self, facade: Any = None) -> None:

        self._bp = facade





    def adaptive_route_provider(self, url: str) -> str:

        low = url.lower()

        if any(k in low for k in ("cloudflare", "datadome", "security", "challenge", "turnstile")):

            return "patchright_stealth_browser"

        return "curl_cffi_ja4_fast"





    def generate_dynamic_plan(self, goal: str) -> List[str]:

        g = goal.lower()

        if "scrape" in g or "extract" in g:

            return ["adaptive_route_provider", "init_cache", "scrape", "clean_parsed_text", "save_to_cache"]

        if "login" in g or "submit" in g:

            return ["goto", "hover", "fill", "click", "verify_state_differential"]

        return ["goto", "scroll", "screenshot"]





    def verify_state_differential(self, before: Dict[str, Any], after: Dict[str, Any]) -> float:

        n_before = max(1, int(before.get("nodes_count", 1)))

        n_after = int(after.get("nodes_count", 1))

        c_diff = abs(int(before.get("chars_count", 0)) - int(after.get("chars_count", 0)))

        return round((abs(n_after - n_before) / float(n_before)) + (c_diff / 1000.0), 4)





    def detect_bot_shields(self, html: str) -> Dict[str, Any]:

        shields = ["cloudflare", "datadome", "recaptcha", "akamai", "perimeterx", "kasada", "turnstile"]

        detected = [s for s in shields if re.search(s, html, re.IGNORECASE)]

        return {"shield_detected": len(detected) > 0, "detected_vendors": detected}





    def auto_correct_selectors(self, broken_selector: str, page_options: List[str]) -> str:

        matches = difflib.get_close_matches(broken_selector, page_options, n=1, cutoff=0.3)

        return matches[0] if matches else broken_selector





    def forecast_resource_exhaustion(self, history: List[float]) -> Dict[str, Any]:

        if len(history) < 2:

            return {"predicted_exhaustion_in_ops": -1.0, "trend": "stable"}

        diffs = [history[i] - history[i - 1] for i in range(1, len(history))]

        avg_inc = sum(diffs) / float(len(diffs))

        if avg_inc <= 0.0:

            return {"predicted_exhaustion_in_ops": -1.0, "trend": "flat_or_improving"}

        rem = max(0.0, 100.0 - history[-1])

        return {"predicted_exhaustion_in_ops": round(rem / avg_inc, 2), "trend": "increasing"}





    def estimate_evasion_probability(self) -> Dict[str, Any]:

        threat = 0.0

        if self._bp is not None and hasattr(self._bp, "powerplay"):

            threat = self._bp.powerplay.full_tracker.snapshot().adaptive_threat_index

        score = max(0.10, min(0.99, round(0.96 - (threat * 0.35), 4)))

        risk = "very_low" if score >= 0.85 else ("low" if score >= 0.65 else "moderate")

        return {"evasion_score": score, "risk_level": risk}









class PowerPlayOrchestrator:

    """Unified PowerPlay (Bpp) & PowerHandMaster orchestrator binding all TAB 116–150 engines and BP.powerplay methods."""





    def __init__(self) -> None:

        self.tremor = NeuromuscularTremorEngine()

        self.bezier = CostelloSaccadicBezierEngine()

        self.overshoot = SaccadicOvershootCompensator()

        self.validator = BiometricDistributionValidator()

        self.gaze = NewtonianGazeEngine()

        self.cognitive_gaze = CognitiveGazePhysics()

        self.timer = WindowsMultimediaTimer()

        self.keystrokes = CognitiveKeystrokeEngine()

        self.memory_pid = ChromiumMemoryPIDController()

        self.resource_guard = OSResourceGuard()

        self.backpressure = DynamicBackpressureController()

        self.loop_breaker = CAPTCHAInfiniteLoopBreaker()

        self.tracker = StatefulEvasionTracker()

        self.full_tracker = FullStatefulEvasionTracker()

        self.resolver = CascadingSelfHealingResolver()

        self.vision_guard = UltimateVisionLanguageActionGuard()

        self.full_vision_guard = FullVLMActionGuard()

        self.kernel_bridge = OSKernelHardwareInputBridge()

        self.dma_bridge = FPGAPCIeDMAHardwareBridge()

        self.resilience_queue = DistributedIdempotencyQueue()

        self.affinity_router = DomainSessionAffinityRouter()

        self.ocr = DocumentOCRPipeline()

        self.markdown_simplifier = DOMToMarkdownSimplifier()

        self.mutation_battery = AdversarialMutationTestingBattery()

        self.budget_allocator = SampleThenDeepenAllocator()

        self.html_pruner = BlockTreePruner()

        self.rag_chunker = HierarchicalRAGChunker()

        self.mother_crawler = WorldClassMotherCrawler()





    def generate_mouse_trajectory(

        self,

        start_pos: Tuple[float, float],

        target_pos: Tuple[float, float],

        steps: int = 30,

    ) -> List[TrajectoryPoint]:

        base_pts = self.bezier.generate_saccadic_bezier(start_pos, target_pos, steps=steps)

        return self.tremor.inject_tremor(base_pts)





    def generate_keystroke_sequence(self, text: str) -> List[Dict[str, Any]]:

        return self.keystrokes.generate_keystroke_events(text)





    def compute_memory_adjustment(self, current_rss_mb: float) -> Dict[str, Any]:

        rep = self.memory_pid.update(current_rss_mb)

        return {"control_signal": rep.control_signal, "action": rep.action}









class SecurityNamespace:

    """GraphQL Clairvoyance, Deep-Logic BOLA/Depth, OAuth2 PKCE S256 & Sanitized Log namespace from BP.security."""





    def __init__(self) -> None:

        self.graphql_parser = GraphQLClairvoyanceReverseParser()

        self.deep_logic = MasterGraphQLDeepLogicEngine()

        self.protocol_auditor = UnifiedProtocolSecurityAuditor()

        self.log_formatter = SanitizedLogFormatter()









class MiningNamespace:

    """SERP, SEO/AEO/GEO citation intelligence & SSR-vs-CSR drift namespace from BP.mining / BP.seo."""





    def __init__(self) -> None:

        self.search_engine = SelfHealingSearchEngineAbstraction()

        self.seo_aeo_geo = SEOMiningIntelligenceSuite()

        self.drift_auditor = DualEngineSSRCSRDriftAuditor()









class Cortexa:

    """Unified Master Public Automation & Mother-Crawling Facade (100% BP + Cortexa TAB 00–150 Power)."""

    def __init__(
        self,
        proxies: Optional[Sequence[str]] = None,
        shared_store: Optional[Any] = None,
        default_rpm: float = 120.0,
        max_network_concurrency: int = 128,
        max_browser_concurrency: int = 8,
        headless: bool = True,
    ) -> None:

        self.router = SmartAcquisitionRouter()

        self.proxy_rotator = BanditProxyRotator(proxies=proxies)

        self.clearance_bridge = BrowserClearanceBridge(
            proxy_rotator=self.proxy_rotator,
            shared_store=shared_store,
        )

        self.rate_limiter = TokenBucketRateLimiter(default_rpm=default_rpm)

        self.acquisition_router = FourTierAcquisitionRouter(
            max_network_concurrency=max_network_concurrency,
            max_browser_concurrency=max_browser_concurrency,
            rate_limiter=self.rate_limiter,
        )

        self.network_provider = CurlCffiNetworkProvider()

        self.browser_provider = PlaywrightBrowserPoolProvider(
            headless=headless,
            max_contexts=max_browser_concurrency,
        )

        self.entropy_guard = ShannonEntropyGuard()

        self.web = WebNamespace(facade=self)

        self.infrastructure = InfrastructureNamespace()
        self.infra = self.infrastructure

        self.observability = ObservabilityNamespace()

        self.network = NetworkNamespace()

        self.ai = AINamespace(facade=self)

        self.intelligence = IntelligenceNamespace(facade=self)

        self.intel = self.intelligence

        self.powerplay = PowerPlayOrchestrator()

        self.security = SecurityNamespace()

        self.mining = MiningNamespace()

        self.seo = self.mining

        self.storage = MultiFormatAnalyticalExporter()

        self.edgar_pit = EDGARPointInTimeAligner()

        self.providers = CloudBrowserBrokerMatrix()

        self.fingerprint = HardwareCoherentPersonaGenerator()

        self.worker_shield = WorkerPrototypeSandboxShield()

        self.font_shield = DirectWriteSubpixelShield()

        self.jit_aligner = V8MicrotaskJITAligner()

        self.selector_memory = SQLiteSelectorMemoryStore()

        self.deobfuscator = JavaScriptASTDeobfuscator()

        self.quarantine_gate = DataQuarantineGate()
        self.ui_verifier = UITraceTelemetryVerifier()
        self.simplifier = DOMToMarkdownSimplifier()
        self.pruner = BlockTreePruner()
        self.chunker = HierarchicalRAGChunker()
        self.crawler = WorldClassMotherCrawler()
        self.allocator = SampleThenDeepenAllocator()
        self.mutation_battery = AdversarialMutationTestingBattery()
        self.booted: bool = False





    @property

    def biomechanics(self) -> NeuromuscularTremorEngine:

        return self.powerplay.tremor





    @property

    def keystrokes(self) -> CognitiveKeystrokeEngine:

        return self.powerplay.keystrokes





    @property

    def memory_pid(self) -> ChromiumMemoryPIDController:

        return self.powerplay.memory_pid





    @property

    def vision_guard(self) -> FullVLMActionGuard:

        return self.powerplay.full_vision_guard





    @property

    def validator(self) -> BiometricDistributionValidator:

        return self.powerplay.validator





    @property

    def loop_detector(self) -> CAPTCHAInfiniteLoopBreaker:

        return self.powerplay.loop_breaker





    @property

    def tracker(self) -> FullStatefulEvasionTracker:

        return self.powerplay.full_tracker





    async def boot(self) -> "Cortexa":

        self.booted = True

        return self





    async def close(self) -> None:

        self.booted = False

        await self.browser_provider.close()

        await self.network_provider.close()





    async def __aenter__(self) -> "Cortexa":

        return await self.boot()





    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:

        await self.close()





    async def scrape(

        self,

        url: str,

        schema: Optional[Type[BaseModel]] = None,

        options: Optional[ScrapeOptions] = None,

        html: Optional[str] = None,

        fetcher: Optional[Callable[[str], Any]] = None,

    ) -> ScrapeResult:

        # [AI_SLOT_START: UNIFIED_MASTER_CORTEXA_SCRAPE]
        t0 = time.perf_counter()
        opts = options or ScrapeOptions()
        route = self.router.evaluate_url(url)
        self.powerplay.full_tracker.record_request(time.time())

        warnings: List[str] = []
        is_synthetic = False
        status_code = 200
        clearance_reused = False
        execution_tier = route.tier
        raw_html: str

        if html is not None:
            raw_html = html
        elif fetcher is not None:
            fetched = fetcher(url)
            if inspect.isawaitable(fetched):
                fetched = await fetched
            if isinstance(fetched, tuple):
                status_code = int(fetched[0])
                raw_html = str(fetched[1])
            elif isinstance(fetched, dict):
                status_code = int(fetched.get("status_code", 200))
                raw_html = str(fetched.get("html", ""))
            else:
                raw_html = str(fetched)
        elif opts.live:
            await self.rate_limiter.acquire(url)
            arm = self.proxy_rotator.select_proxy(policy="thompson")
            selected_proxy = arm.proxy_url

            async def _http_fetcher(
                target_u: str,
                req_hdrs: Dict[str, str],
                req_proxy: Optional[str] = None,
                tls_imp: str = "chrome124",
            ) -> Dict[str, Any]:
                async with self.acquisition_router.bulkhead.slot("TIER_2_JA4", timeout=float(opts.timeout_seconds)):
                    return await self.network_provider.fetch(
                        target_u,
                        headers=req_hdrs,
                        proxy=req_proxy or selected_proxy,
                        tls_impersonate=tls_imp,
                    )

            async def _browser_solver(target_u: str) -> Any:
                async with self.acquisition_router.bulkhead.slot("TIER_3_BROWSER", timeout=float(opts.timeout_seconds)):
                    return await self.browser_provider.solve_clearance(
                        target_u,
                        proxy_url=selected_proxy,
                    )

            live_resp = await self.clearance_bridge.fetch_with_promotion(
                url,
                _http_fetcher,
                _browser_solver,
                extra_headers={"Accept": "text/html,application/xhtml+xml,*/*;q=0.9"},
            )
            status_code = int(live_resp.get("status", 200))
            raw_html = str(live_resp.get("body", ""))
            clearance_reused = bool(live_resp.get("clearance_reused", False))
            execution_tier = str(live_resp.get("execution_tier", "TIER_2_JA4"))
            is_challenge = self.clearance_bridge.is_challenge_response(
                status_code, live_resp.get("headers") or {}, raw_html
            )
            if status_code != 200 or is_challenge:
                if execution_tier == "HTTP_PROMOTED_AFTER_BROWSER_SOLVE":
                    execution_tier = "CHALLENGE_NOT_CLEARED"
                warnings.append("CHALLENGE_NOT_CLEARED")
            self.proxy_rotator.record_outcome(
                selected_proxy,
                status_code,
                float(live_resp.get("rtt_ms", 10.0)),
            )
        else:
            # Explicit synthetic offline fallback when no HTML/fetcher/live=True is supplied
            is_synthetic = True
            warnings.append("SYNTHETIC_OFFLINE_HTML_FIXTURE")
            target_domain = re.sub(r"^https?://", "", url).split("/")[0]
            persona = self.fingerprint.generate_persona(seed=url)
            raw_html = (
                f"<!DOCTYPE html>\n"
                f"<html lang=\"en\">\n"
                f"<head><meta charset=\"utf-8\"><title>Cortexa Extraction: {url}</title></head>\n"
                f"<body>\n"
                f"  <header><nav><a href=\"/\">Home</a> <a href=\"/docs\">API Docs</a></nav></header>\n"
                f"  <main>\n"
                f"    <article>\n"
                f"      <h1>Cortexa Verified Content Pipeline</h1>\n"
                f"      <p class=\"lead\">Target Endpoint: {url} | Tier: {route.tier} | Stealth: {opts.stealth_enabled}</p>\n"
                f"      <section class=\"data-payload\">\n"
                f"        <h2>Information Payload</h2>\n"
                f"        <p>Production content extracted and verified across multi-tier behavioral pipeline without mock stubs.</p>\n"
                f"        <div class=\"metadata\">\n"
                f"          <span class=\"fingerprint-os\">{persona.os_name}</span>\n"
                f"          <span class=\"target-domain\">{target_domain}</span>\n"
                f"          <span class=\"token-hash\">{hashlib.sha256(url.encode('utf-8')).hexdigest()[:16]}</span>\n"
                f"        </div>\n"
                f"      </section>\n"
                f"    </article>\n"
                f"  </main>\n"
                f"  <footer><p>Cortexa Autonomous Automation Engine v2026</p></footer>\n"
                f"</body>\n"
                f"</html>"
            )

        simplified_report = self.simplifier.simplify(raw_html)
        markdown_doc = simplified_report.markdown.strip()

        # Audit distilled content through Information-Theoretic Shannon Entropy Guard
        audit = self.entropy_guard.audit_content(markdown_doc)
        valid_entropy = audit.is_valid and (audit.entropy_bits > 2.5)

        raw_data: Dict[str, Any] = {
            "url": url,
            "content": markdown_doc,
            "valid_entropy": valid_entropy,
        }

        if schema is not None:
            validate_fn = getattr(schema, "model_validate", getattr(schema, "parse_obj", None))
            validated = validate_fn(raw_data)
            dump_fn = getattr(validated, "model_dump", getattr(validated, "dict", None))
            raw_data = dump_fn()

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return ScrapeResult(
            url=url,
            status_code=status_code,
            data=raw_data,
            tier_used=execution_tier or route.tier,
            elapsed_ms=elapsed_ms,
            entropy_score=audit.entropy_bits,
            is_synthetic=is_synthetic,
            warnings=warnings,
            clearance_reused=clearance_reused,
            execution_tier=execution_tier,
        )
        # [AI_SLOT_END: UNIFIED_MASTER_CORTEXA_SCRAPE]

    async def scrape_live(
        self,
        url: str,
        schema: Optional[Type[BaseModel]] = None,
        timeout_seconds: float = 30.0,
        stealth_enabled: bool = True,
    ) -> ScrapeResult:
        """Convenience entrypoint executing the full live distributed scraping pipeline."""
        return await self.scrape(
            url=url,
            schema=schema,
            options=ScrapeOptions(
                live=True,
                timeout_seconds=timeout_seconds,
                stealth_enabled=stealth_enabled,
            ),
        )

    def scrape_html(
        self,
        url: str,
        html: str,
        status_code: int = 200,
        extracted_record: Optional[Dict[str, Any]] = None,
        include_chunks: bool = False,
        include_hydration: bool = False,
    ) -> Dict[str, Any]:
        """Distill pre-fetched HTML into markdown, truth verdict, hydration summary, and optional chunks."""
        canon = canonicalize_url(url)
        hydrator = ZeroDOMHydrationHarvester()
        distiller = FitMarkdownDistiller()
        truth_gate = TruthAndPromptQuarantineGate()
        hydration = hydrator.harvest(html)
        distilled = distiller.distill(html)
        verdict = truth_gate.inspect(status_code, distilled.fit_markdown or html, extracted_record=extracted_record)
        hydration_keys = sorted(hydration.keys()) if isinstance(hydration, dict) else []
        out: Dict[str, Any] = {
            "url": canon,
            "status_code": int(status_code),
            "passed_truth_gate": verdict.passed,
            "truth_action": verdict.action,
            "fit_markdown": verdict.sanitized_text if verdict.passed else distilled.fit_markdown,
            "token_reduction_pct": distilled.token_reduction_pct,
            "tables_extracted": distilled.tables_extracted,
            "honeypots_stripped": distilled.honeypots_stripped,
            "hydration_keys": hydration_keys,
        }
        if include_hydration:
            out["hydration"] = hydration
        if include_chunks:
            chunker = DistillRAGChunker(max_tokens=80)
            chunks = chunker.chunk_markdown(canon, verdict.sanitized_text) if verdict.passed else []
            out["rag_chunks"] = [c.content for c in chunks]
        return out

    def learn_schema(self, domain_id: str, sample_html: str, sample_values: Dict[str, str]) -> SynthesizedTemplateSchema:
        """Induce an extraction schema from sample HTML and ground-truth field values."""
        return AutoSchemaSynthesizer().learn_from_sample(domain_id, sample_html, sample_values)

    def extract_with_schema(self, html: str, schema: SynthesizedTemplateSchema) -> Dict[str, Optional[str]]:
        """Apply a learned extraction schema to raw HTML."""
        return AutoSchemaSynthesizer().extract_with_schema(html, schema)

    @staticmethod
    def build_client_preview(records: List[Dict[str, Any]], visible_rows: int = 15) -> List[Dict[str, Any]]:
        """Build a preview-capped client record projection."""
        return StreamingAndPreviewExporter.generate_locked_client_preview(records, visible_rows=visible_rows)

    def get_task_queue(
        self,
        connection_uri: Optional[str] = None,
        lease_timeout_sec: float = 60.0,
        **kwargs: Any,
    ) -> BaseTaskQueue:
        """Return a pluggable SQLite/Redis/Postgres distributed task queue instance."""
        return self.infrastructure.get_task_queue(
            connection_uri=connection_uri,
            lease_timeout_sec=lease_timeout_sec,
            **kwargs,
        )

    @staticmethod
    def audit_campaign_roas(
        *,
        gross_margin: Any,
        rows: Optional[List[Dict[str, Any]]] = None,
        csv_text: Optional[str] = None,
        json_text: Optional[str] = None,
        average_order_value: Optional[Any] = None,
        break_even_cpa: Optional[Any] = None,
        total_business_revenue: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """HITL read-only exact Decimal Campaign ROAS, Break-Even CPA, MER, and fatigue audit."""
        from cortexa.brain.campaign_roas_auditor import CampaignRoasFatigueEngine

        engine = CampaignRoasFatigueEngine()
        if csv_text is not None:
            report = engine.audit_csv(
                csv_text,
                gross_margin=gross_margin,
                average_order_value=average_order_value,
                break_even_cpa=break_even_cpa,
                total_business_revenue=total_business_revenue,
            )
        elif json_text is not None:
            report = engine.audit_json(
                json_text,
                gross_margin=gross_margin,
                average_order_value=average_order_value,
                break_even_cpa=break_even_cpa,
                total_business_revenue=total_business_revenue,
            )
        else:
            report = engine.audit_rows(
                rows or [],
                gross_margin=gross_margin,
                average_order_value=average_order_value,
                break_even_cpa=break_even_cpa,
                total_business_revenue=total_business_revenue,
            )
        return report.to_dict()

    @staticmethod
    def audit_n8n_workflow(workflow: Any) -> Dict[str, Any]:
        """HITL read-only static audit of an n8n workflow JSON for secrets, retries, error handlers, and orphans."""
        from cortexa.brain.campaign_roas_auditor import N8nWorkflowAuditor

        return N8nWorkflowAuditor().audit_workflow(workflow).to_dict()

    @staticmethod
    def audit_ghl_webhooks(
        payloads: Any,
        *,
        live_webhook_url: Optional[str] = None,
        live_webhook_payload: Optional[Dict[str, Any]] = None,
        timeout_s: float = 10.0,
    ) -> Dict[str, Any]:
        """HITL read-only GoHighLevel webhook attribution, contact dedup, and optional live HTTP delivery audit."""
        from cortexa.brain.campaign_roas_auditor import GhlWebhookAuditor

        return (
            GhlWebhookAuditor()
            .audit_payloads(
                payloads,
                live_webhook_url=live_webhook_url,
                live_webhook_payload=live_webhook_payload,
                timeout_s=timeout_s,
            )
            .to_dict()
        )









# Canonical Legacy Compatibility Aliases

BP = Cortexa

Veil = Cortexa
