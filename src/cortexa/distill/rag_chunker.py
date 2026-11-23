"""DataMan (arXiv:2502.19363) Quality/Diversity Sampler & Hierarchical Breadcrumb RAG Chunker."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import re
from typing import Dict, List, Optional, Sequence


@dataclass(frozen=True)
class SemanticRAGChunk:
    chunk_id: str
    url: str
    heading_breadcrumb: str
    content: str
    token_count: int
    lexical_cohesion_with_prev: float
    quality_score: float = 1.0


def dataman_sampling_probabilities(
    quality_scores: Sequence[float],
    domains: Optional[Sequence[str]] = None,
    temperature: float = 0.5,
) -> List[float]:
    """Compute temperature-scaled softmax quality probabilities balanced with inverse domain frequency."""
    if not quality_scores:
        return []
    tau = max(1e-4, float(temperature))
    max_s = max(float(x) for x in quality_scores)
    dom_weights = [1.0] * len(quality_scores)
    if domains and len(domains) == len(quality_scores):
        counts: Dict[str, int] = {}
        for d in domains:
            counts[d] = counts.get(d, 0) + 1
        dom_weights = [1.0 / math.sqrt(counts[d]) for d in domains]

    raw = [math.exp((float(s) - max_s) / tau) * dw for s, dw in zip(quality_scores, dom_weights)]
    total = sum(raw) or 1.0
    return [w / total for w in raw]


def lexical_jaccard_cohesion(text_a: str, text_b: str) -> float:
    """Compute lexical token Jaccard similarity between adjacent text fragments."""
    words_a = set(re.findall(r"[a-z0-9\u0980-\u09ff]{2,}", (text_a or "").lower()))
    words_b = set(re.findall(r"[a-z0-9\u0980-\u09ff]{2,}", (text_b or "").lower()))
    if not words_a or not words_b:
        return 0.0
    return round(len(words_a & words_b) / len(words_a | words_b), 4)


class HierarchicalRAGChunker:
    """Splits Markdown into token-budgeted chunks while preserving H1 > H2 > H3 breadcrumbs."""

    def __init__(self, max_tokens: int = 80, cohesion_split_threshold: float = 0.08) -> None:
        self.max_tokens = max(15, int(max_tokens))
        self.cohesion_split_threshold = float(cohesion_split_threshold)

    def chunk_markdown(self, url: str, markdown: str, quality_score: float = 1.0) -> List[SemanticRAGChunk]:
        """Split markdown into context-preserved chunks carrying hierarchical breadcrumbs."""
        if not (markdown or "").strip():
            return []
        headings: Dict[int, str] = {}
        chunks: List[SemanticRAGChunk] = []
        cur_paras: List[str] = []
        cur_tokens = 0
        cur_breadcrumb = "Root"
        prev_chunk_text = ""

        def _flush() -> None:
            nonlocal cur_paras, cur_tokens, prev_chunk_text
            if not cur_paras:
                return
            body = "\n\n".join(cur_paras)
            full_text = f"[{cur_breadcrumb}]\n{body}" if cur_breadcrumb != "Root" else body
            cohesion = lexical_jaccard_cohesion(prev_chunk_text, body) if prev_chunk_text else 1.0
            cid = hashlib.sha256(f"{url}:{len(chunks)}:{full_text}".encode("utf-8")).hexdigest()[:12]
            chunks.append(
                SemanticRAGChunk(
                    chunk_id=cid,
                    url=url,
                    heading_breadcrumb=cur_breadcrumb,
                    content=full_text,
                    token_count=max(1, len(full_text.split())),
                    lexical_cohesion_with_prev=cohesion,
                    quality_score=float(quality_score),
                )
            )
            prev_chunk_text = body
            cur_paras = []
            cur_tokens = 0

        for raw_block in re.split(r"\n\s*\n", markdown.strip()):
            block = raw_block.strip()
            if not block:
                continue
            hm = re.match(r"^(#{1,3})\s+(.*)$", block)
            if hm:
                _flush()
                lvl = len(hm.group(1))
                headings[lvl] = hm.group(2).strip()
                for k in list(headings.keys()):
                    if k > lvl:
                        del headings[k]
                cur_breadcrumb = " > ".join(headings[k] for k in sorted(headings.keys()))
                continue

            b_toks = len(block.split())
            if cur_paras and (cur_tokens + b_toks > self.max_tokens):
                _flush()
            cur_paras.append(block)
            cur_tokens += b_toks

        _flush()
        return chunks

