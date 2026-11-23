"""Unified 8-Pillar Multi-Worker Async Deep Site Crawler & Corpus Orchestrator."""
from __future__ import annotations


from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse


from cortexa.crawler.checkpoint import CrashResilientCheckpointStore
from cortexa.crawler.dedup import SimHashDeduplicator, canonicalize_url
from cortexa.crawler.delta_store import DeltaCrawlStore
from cortexa.crawler.frontier import PriorityCrawlFrontier
from cortexa.crawler.host_budget import SampleThenDeepenAllocator
from cortexa.distill.fit_markdown import FitMarkdownDistiller
from cortexa.distill.rag_chunker import HierarchicalRAGChunker, SemanticRAGChunk, dataman_sampling_probabilities
from cortexa.distill.truth_gate import TruthAndPromptQuarantineGate




_ANCHOR_RE = re.compile(r"""<a[^>]+href=["']([^"'#]+)["'][^>]*>(.*?)</a>""", re.IGNORECASE | re.DOTALL)




@dataclass
class CrawledPageRecord:
    url: str
    depth: int
    quality_score: float
    delta_status: str
    fit_markdown: str
    chunks: List[SemanticRAGChunk] = field(default_factory=list)
    dataman_probability: float = 0.0




@dataclass
class DeepCrawlSummary:
    crawl_id: str
    pages: List[CrawledPageRecord]
    quarantined_urls: List[str]
    duplicates_skipped: int
    total_chunks: int




class DeepSiteCrawler:
    """Multi-worker deep crawler uniting Craw4LLM frontier, ICC1 host budget, SimHash dedup, Truth Gate, and RAG chunking."""


    def __init__(
        self,
        fetcher: Callable[[str], Awaitable[Tuple[int, str]]],
        checkpoint_db: str | Path = ":memory:",
        delta_db: str | Path = ":memory:",
        probe_sample_size: int = 3,
        max_host_pages: int = 50,
    ) -> None:
        self._fetcher = fetcher
        self.checkpoint = CrashResilientCheckpointStore(checkpoint_db)
        self.delta_store = DeltaCrawlStore(delta_db)
        self.dedup = SimHashDeduplicator(max_hamming_distance=3)
        self.host_allocator = SampleThenDeepenAllocator(probe_sample_size=probe_sample_size, max_host_pages=max_host_pages)
        self.truth_gate = TruthAndPromptQuarantineGate()
        self.distiller = FitMarkdownDistiller()
        self.chunker = HierarchicalRAGChunker(max_tokens=80)


    async def crawl(
        self,
        seed_urls: Sequence[str],
        query: str = "",
        crawl_id: str = "default_crawl",
        max_pages: int = 20,
        max_depth: int = 3,
        same_domain_only: bool = True,
    ) -> DeepCrawlSummary:
        # [AI_SLOT_START: ORCHESTRATE_8PILLAR_DEEP_SITE_CRAWL]
        frontier = PriorityCrawlFrontier(target_query=query, max_depth=max_depth)
        allowed_hosts = {(urlparse(u).hostname or "").lower() for u in seed_urls if u}


        for s_url in seed_urls:
            if frontier.push(s_url, depth=0, parent_score=1.0):
                self.checkpoint.enqueue_if_new(crawl_id, s_url, depth=0, priority_score=1.0)


        pages: List[CrawledPageRecord] = []
        quarantined: List[str] = []
        dups_skipped = 0


        while len(frontier) > 0 and len(pages) < int(max_pages):
            item = frontier.pop()
            if item is None:
                break
            if not self.host_allocator.can_fetch_more(item.url):
                continue


            status_code, html = await self._fetcher(item.url)
            distilled = self.distiller.distill(html)
            verdict = self.truth_gate.inspect(status_code, distilled.fit_markdown or html)
            if not verdict.passed:
                quarantined.append(item.url)
                self.host_allocator.record_page_quality(item.url, 0.1)
                continue


            html_without_anchors = _ANCHOR_RE.sub(" ", html or "")
            non_anchor_md = self.distiller.distill(html_without_anchors).fit_markdown
            _, _ = self.truth_gate.sanitize_prompt_injections(non_anchor_md)
            clean_body = self.truth_gate.sanitize_prompt_injections(non_anchor_md)[0] if non_anchor_md else verdict.sanitized_text
            _md_link_re = re.compile(r"\x5b([^\x5d]*)\x5d\x28[^\x29]+\x29")
            dedup_lines = [
                _md_link_re.sub(r"\1", ln)
                for ln in clean_body.splitlines()
                if _md_link_re.sub("", ln).strip()
            ]
            content_body = "\n".join(dedup_lines).strip() or verdict.sanitized_text
            is_dup, _, _, _ = self.dedup.check_and_add_content(content_body, url=item.url)
            if is_dup:
                dups_skipped += 1
                continue


            q_score = round(min(1.0, max(0.2, verdict.shannon_entropy / 5.0)), 4)
            self.host_allocator.record_page_quality(item.url, q_score)
            delta = self.delta_store.evaluate_and_upsert(item.url, verdict.sanitized_text, http_status=status_code)
            chunks = self.chunker.chunk_markdown(item.url, verdict.sanitized_text, quality_score=q_score)
            if hasattr(self.checkpoint, "save_page_checkpoint"):
                self.checkpoint.save_page_checkpoint(
                    crawl_id=crawl_id,
                    url=item.url,
                    status_code=status_code,
                    body=verdict.sanitized_text,
                    resolved_tier="TIER_1_HTTP",
                )
            else:
                self.checkpoint.mark_completed(crawl_id, item.url, status_code=status_code)


            pages.append(
                CrawledPageRecord(
                    url=item.url,
                    depth=item.depth,
                    quality_score=q_score,
                    delta_status=delta.status,
                    fit_markdown=verdict.sanitized_text,
                    chunks=chunks,
                )
            )


            if item.depth < max_depth:
                for m_a in _ANCHOR_RE.finditer(html or ""):
                    child_u = canonicalize_url(m_a.group(1), base_url=item.url)
                    if not child_u:
                        continue
                    c_host = (urlparse(child_u).hostname or "").lower()
                    if same_domain_only and c_host not in allowed_hosts:
                        continue
                    anchor_txt = " ".join(re.sub(r"<[^>]+>", " ", m_a.group(2)).split())
                    if frontier.push(child_u, anchor_text=anchor_txt, depth=item.depth + 1, parent_score=q_score, parent_url=item.url):
                        self.checkpoint.enqueue_if_new(crawl_id, child_u, depth=item.depth + 1, priority_score=q_score)


        probs = dataman_sampling_probabilities(
            [p.quality_score for p in pages],
            domains=[(urlparse(p.url).hostname or "") for p in pages],
        )
        for p, prob in zip(pages, probs):
            p.dataman_probability = prob


        total_chunks = sum(len(p.chunks) for p in pages)
        return DeepCrawlSummary(crawl_id, pages, quarantined, dups_skipped, total_chunks)
        # [AI_SLOT_END: ORCHESTRATE_8PILLAR_DEEP_SITE_CRAWL]


    def close(self) -> None:
        self.checkpoint.close()
        self.delta_store.close()
