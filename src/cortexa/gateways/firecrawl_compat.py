"""Firecrawl & Crawl4AI 100% Schema-Compatible Drop-In Replacement Adapter."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from cortexa.crawler.dedup import canonicalize_url
from cortexa.distill.block_tree_pruner import HtmlRAGBlockTreePruner
from cortexa.distill.fit_markdown import FitMarkdownDistiller


_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_DESC_RE = re.compile(r"""<meta[^>]+name=["']description["'][^>]+content=["']([^"']*)["']""", re.IGNORECASE)
_HREF_RE = re.compile(r"""<a[^>]+href=["']([^"'#]+)["']""", re.IGNORECASE)


class FirecrawlDropInAdapter:
    """Drop-in replacement for FirecrawlApp and Crawl4AI returning 100% compatible response payloads."""

    def __init__(self) -> None:
        self.distiller = FitMarkdownDistiller()
        self.pruner = HtmlRAGBlockTreePruner()
        self._cache: Dict[Tuple[str, int, str, int], Dict[str, Any]] = {}

    def scrape_html_compatible(self, url: str, html: str, query: str = "", token_budget: int = 200) -> Dict[str, Any]:
        # [AI_SLOT_START: BUILD_FIRECRAWL_COMPATIBLE_RESPONSE]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Distill `raw_markdown` and `fit_markdown` via `self.distiller.distill(html)` and prune `simplified_html` via `self.pruner.prune`.
        # 2. Extract `<title>`, `<meta name="description">`, and resolved `<a href>` links.
        # 3. Return `{"success": True, "data": {"markdown": ..., "fit_markdown": ..., "simplified_html": ..., "links": ..., "metadata": ...}}`.
        canon = canonicalize_url(url)
        cache_key = (canon, hash(html or ""), query, token_budget)
        if cache_key in self._cache:
            return self._cache[cache_key]

        dist = self.distiller.distill(html)
        pruned = self.pruner.prune(html, query=query, token_budget=token_budget)

        m_title = _TITLE_RE.search(html or "")
        m_desc = _DESC_RE.search(html or "")
        links: List[str] = []
        for m_a in _HREF_RE.finditer(html or ""):
            raw_href = m_a.group(1).strip()
            if raw_href.startswith(("javascript:", "mailto:", "tel:")):
                continue
            resolved = canonicalize_url(raw_href, base_url=canon)
            if resolved and resolved not in links:
                links.append(resolved)

        res = {
            "success": True,
            "data": {
                "markdown": dist.raw_markdown,
                "fit_markdown": dist.fit_markdown,
                "simplified_html": pruned.simplified_html,
                "links": links,
                "metadata": {
                    "sourceURL": canon,
                    "title": " ".join(m_title.group(1).split()) if m_title else "",
                    "description": m_desc.group(1).strip() if m_desc else "",
                    "tokenReductionPct": dist.token_reduction_pct,
                    "savedFlopsRatio": pruned.saved_flops_ratio,
                },
            },
        }
        if len(self._cache) > 256:
            self._cache.clear()
        self._cache[cache_key] = res
        return res
        # [AI_SLOT_END: BUILD_FIRECRAWL_COMPATIBLE_RESPONSE]

