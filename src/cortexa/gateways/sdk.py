"""Clean Modular Async & Sync Python SDK Facade (`from cortexa import Cortexa`)."""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Sequence
import asyncio
import inspect
import time
import urllib.request

from cortexa.crawler.dedup import canonicalize_url
from cortexa.distill.auto_schema import AutoSchemaSynthesizer, SynthesizedTemplateSchema
from cortexa.distill.fit_markdown import FitMarkdownDistiller
from cortexa.distill.hydration_harvester import ZeroDOMHydrationHarvester
from cortexa.distill.rag_chunker import HierarchicalRAGChunker
from cortexa.distill.truth_gate import TruthAndPromptQuarantineGate
from cortexa.infra.file_exporters import StreamingAndPreviewExporter


class Cortexa:
    """Primary Developer SDK Facade uniting L1–L4 extraction, stealth, crawling, and Zero-Pitch Proof generation."""

    def __init__(self) -> None:
        self.hydrator = ZeroDOMHydrationHarvester()
        self.distiller = FitMarkdownDistiller()
        self.truth_gate = TruthAndPromptQuarantineGate()
        self.schema_synth = AutoSchemaSynthesizer()
        self.chunker = HierarchicalRAGChunker(max_tokens=80)

    async def boot(self) -> "Cortexa":
        return self

    async def close(self) -> None:
        return None

    async def __aenter__(self) -> "Cortexa":
        return await self.boot()

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.close()

    async def scrape(
        self,
        url: str,
        html: Optional[str] = None,
        status_code: int = 200,
        extracted_record: Optional[Dict[str, Any]] = None,
        fetcher: Optional[Callable[[str], Awaitable[tuple[int, str]] | tuple[int, str]]] = None,
        timeout_sec: float = 15.0,
    ) -> Dict[str, Any]:
        """Async unified scrape entrypoint matching the root facade contract."""
        t0 = time.perf_counter()
        raw_html = html
        eff_status = int(status_code)
        if raw_html is None:
            if fetcher is not None:
                fetched = fetcher(url)
                if inspect.isawaitable(fetched):
                    fetched = await fetched
                eff_status, raw_html = int(fetched[0]), str(fetched[1])
            else:
                def _urllib_get() -> tuple[int, str]:
                    req = urllib.request.Request(url, headers={"User-Agent": "Cortexa/1.0"})
                    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                        charset = resp.headers.get_content_charset() or "utf-8"
                        return int(resp.status), resp.read().decode(charset, errors="replace")
                eff_status, raw_html = await asyncio.to_thread(_urllib_get)
        result = self.scrape_html(url, raw_html, status_code=eff_status, extracted_record=extracted_record)
        result["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 3)
        return result

    def scrape_html(
        self,
        url: str,
        html: str,
        status_code: int = 200,
        extracted_record: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        # [AI_SLOT_START: EXECUTE_UNIFIED_SDK_SCRAPE_PIPELINE]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Canonicalize `url`, harvest zero-DOM SSR hydration (`self.hydrator.harvest`), and distill `fit_markdown` (`self.distiller.distill`).
        # 2. Validate through `self.truth_gate.inspect` and chunk into `SemanticRAGChunk` items.
        canon = canonicalize_url(url)
        hydration = self.hydrator.harvest(html)
        distilled = self.distiller.distill(html)
        verdict = self.truth_gate.inspect(status_code, distilled.fit_markdown or html, extracted_record=extracted_record)
        chunks = self.chunker.chunk_markdown(canon, verdict.sanitized_text) if verdict.passed else []
        return {
            "url": canon,
            "status_code": int(status_code),
            "passed_truth_gate": verdict.passed,
            "truth_action": verdict.action,
            "fit_markdown": verdict.sanitized_text if verdict.passed else distilled.fit_markdown,
            "token_reduction_pct": distilled.token_reduction_pct,
            "tables_extracted": distilled.tables_extracted,
            "honeypots_stripped": distilled.honeypots_stripped,
            "hydration": hydration,
            "rag_chunks": [c.content for c in chunks],
        }
        # [AI_SLOT_END: EXECUTE_UNIFIED_SDK_SCRAPE_PIPELINE]

    def learn_schema(self, domain_id: str, sample_html: str, sample_values: Dict[str, str]) -> SynthesizedTemplateSchema:
        return self.schema_synth.learn_from_sample(domain_id, sample_html, sample_values)

    def extract_with_schema(self, html: str, schema: SynthesizedTemplateSchema) -> Dict[str, Optional[str]]:
        return self.schema_synth.extract_with_schema(html, schema)

    @staticmethod
    def build_client_preview(records: Sequence[Mapping[str, Any]], visible_rows: int = 15) -> List[Dict[str, Any]]:
        return StreamingAndPreviewExporter.generate_locked_client_preview(records, visible_rows=visible_rows)

