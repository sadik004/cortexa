"""Real SERP Autocomplete, People-Also-Ask (PAA), AI Overview (AIO) & Cannibalization Miner."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
from typing import Dict, List, Optional, Sequence
from urllib.parse import urlparse

from cortexa.crawler.dedup import canonicalize_url


@dataclass(frozen=True)
class PAANode:
    question: str
    answer_snippet: str
    depth: int = 1


@dataclass(frozen=True)
class AIOBrandAudit:
    query: str
    aio_present: bool
    cited_urls: List[str]
    brand_cited: bool
    brand_rank: Optional[int]
    competitor_hits: Dict[str, List[int]]
    summary_text: str


@dataclass(frozen=True)
class CannibalizationReport:
    query_a: str
    query_b: str
    jaccard_similarity: float
    shared_urls: List[str]
    is_cannibalized: bool
    recommendation: str


class SERPAndAIOIntelligenceMiner:
    """Zero-mock SERP intelligence engine for Suggest JSON, PAA accordions, AI Overviews, and Jaccard cannibalization."""

    _PAA_BLOCK_RE = re.compile(
        r"""<div[^>]+(?:data-q=["']([^"']+)["']|class=["'][^"']*related-question-pair[^"']*["'])[^>]*>(.*?)</div>""",
        re.IGNORECASE | re.DOTALL,
    )
    _PAA_OPEN_RE = re.compile(
        r"""<(?P<tag>div)\b(?=[^>]*?(?:data-q\s*=\s*["'][^"']+["']|class\s*=\s*["'][^"']*related-question-pair[^"']*["']))(?:[^>"']|"[^"]*"|'[^']*')*>""",
        re.IGNORECASE | re.DOTALL,
    )
    _DATA_Q_RE = re.compile(r"""\bdata-q\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
    _QUESTION_TEXT_RE = re.compile(r"([A-Z][^<>?]{5,140}\?)")
    _AIO_CONTAINER_RE = re.compile(
        r"""<(?:div|section)[^>]+(?:data-aio=["']true["']|data-attrid=["']wa:/description["']|class=["'][^"']*ai-overview[^"']*["'])[^>]*>(.*?)</(?:div|section)>""",
        re.IGNORECASE | re.DOTALL,
    )
    _AIO_OPEN_RE = re.compile(
        r"""<(?P<tag>div|section)\b(?=[^>]*?(?:data-aio\s*=\s*["']true["']|data-attrid\s*=\s*["']wa:/description["']|class\s*=\s*["'][^"']*ai-overview[^"']*["']))(?:[^>"']|"[^"]*"|'[^']*')*>""",
        re.IGNORECASE | re.DOTALL,
    )
    _HREF_RE = re.compile(r"""<a[^>]+href=["'](https?://[^"'#]+)["']""", re.IGNORECASE)

    @staticmethod
    def _extract_balanced_elements(html: str, open_re: re.Pattern[str]) -> List[tuple[re.Match[str], str]]:
        """Extract balanced container inner HTML by tracking nested open/close tag depth."""
        results: List[tuple[re.Match[str], str]] = []
        if not html:
            return results
        pos = 0
        n = len(html)
        tag_cache: Dict[str, re.Pattern[str]] = {}
        while pos < n:
            m_open = open_re.search(html, pos)
            if not m_open:
                break
            tag_name = m_open.group("tag").lower()
            inner_start = m_open.end()
            if m_open.group(0).rstrip().endswith("/>"):
                results.append((m_open, ""))
                pos = inner_start
                continue
            tag_re = tag_cache.get(tag_name)
            if tag_re is None:
                tag_re = re.compile(
                    rf"""<(/?){re.escape(tag_name)}\b(?:[^>"']|"[^"]*"|'[^']*')*>""",
                    re.IGNORECASE | re.DOTALL,
                )
                tag_cache[tag_name] = tag_re
            depth = 1
            close_start = n
            close_end = n
            for m_tok in tag_re.finditer(html, inner_start):
                tok_str = m_tok.group(0)
                if m_tok.group(1) == "/":
                    depth -= 1
                    if depth == 0:
                        close_start = m_tok.start()
                        close_end = m_tok.end()
                        break
                elif not tok_str.rstrip().endswith("/>"):
                    depth += 1
            results.append((m_open, html[inner_start:close_start]))
            pos = close_end
        return results

    @staticmethod
    def parse_autocomplete_response(raw_json_or_text: str) -> List[str]:
        raw = (raw_json_or_text or "").strip()
        if not raw:
            return []
        if raw.startswith(("{", "[")):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list) and len(parsed) >= 2 and isinstance(parsed[1], list):
                    return [str(x).strip() for x in parsed[1] if isinstance(x, str) and str(x).strip()]
                if isinstance(parsed, dict) and isinstance(parsed.get("suggestions"), list):
                    return [str(x).strip() for x in parsed["suggestions"] if str(x).strip()]
            except (json.JSONDecodeError, ValueError, TypeError) as err:
                return [ln.strip() for ln in raw.splitlines() if ln.strip()]
        return [ln.strip() for ln in raw.splitlines() if ln.strip()]

    def extract_paa_from_html(self, serp_html: str, depth: int = 1) -> List[PAANode]:
        # [AI_SLOT_START: EXTRACT_REAL_PAA_NODES_FROM_SERP_HTML]
        nodes: List[PAANode] = []
        seen_q: set[str] = set()
        for m_open, inner in self._extract_balanced_elements(serp_html or "", self._PAA_OPEN_RE):
            dq_match = self._DATA_Q_RE.search(m_open.group(0))
            q_attr = (dq_match.group(1) if dq_match else "").strip()
            plain = " ".join(re.sub(r"<[^>]+>", " ", inner).split()).strip()
            if not q_attr:
                qm = self._QUESTION_TEXT_RE.search(plain)
                if qm:
                    q_attr = qm.group(1).strip()
                    plain = plain.replace(q_attr, "", 1).strip()
            if q_attr and q_attr.lower() not in seen_q:
                seen_q.add(q_attr.lower())
                nodes.append(PAANode(question=q_attr, answer_snippet=plain, depth=int(depth)))
        return nodes
        # [AI_SLOT_END: EXTRACT_REAL_PAA_NODES_FROM_SERP_HTML]

    def audit_ai_overview_html(
        self,
        serp_html: str,
        query: str,
        brand_domain: str,
        competitor_domains: Optional[Sequence[str]] = None,
    ) -> AIOBrandAudit:
        # [AI_SLOT_START: AUDIT_SERP_AI_OVERVIEW_CITATIONS]
        containers = self._extract_balanced_elements(serp_html or "", self._AIO_OPEN_RE)
        if not containers:
            return AIOBrandAudit(query, False, [], False, None, {}, "")

        _, aio_inner = containers[0]
        cited: List[str] = []
        for m_href in self._HREF_RE.finditer(aio_inner):
            u = canonicalize_url(m_href.group(1))
            if u and u not in cited:
                cited.append(u)

        summary = " ".join(re.sub(r"<[^>]+>", " ", aio_inner).split()).strip()
        b_dom = brand_domain.lower().strip()
        brand_rank: Optional[int] = None
        comp_hits: Dict[str, List[int]] = {c.lower(): [] for c in (competitor_domains or ())}

        for idx, u in enumerate(cited, 1):
            host = (urlparse(u).hostname or "").lower()
            if brand_rank is None and (host == b_dom or host.endswith("." + b_dom)):
                brand_rank = idx
            for c_dom in comp_hits:
                if host == c_dom or host.endswith("." + c_dom):
                    comp_hits[c_dom].append(idx)

        return AIOBrandAudit(
            query=query,
            aio_present=True,
            cited_urls=cited,
            brand_cited=(brand_rank is not None),
            brand_rank=brand_rank,
            competitor_hits=comp_hits,
            summary_text=summary,
        )
        # [AI_SLOT_END: AUDIT_SERP_AI_OVERVIEW_CITATIONS]

    @staticmethod
    def compute_serp_cannibalization(
        query_a: str,
        query_b: str,
        urls_a: Sequence[str],
        urls_b: Sequence[str],
        threshold: float = 0.40,
    ) -> CannibalizationReport:
        set_a = {canonicalize_url(u) for u in urls_a if u and u.strip()}
        set_b = {canonicalize_url(u) for u in urls_b if u and u.strip()}
        shared = sorted(set_a & set_b)
        union_n = len(set_a | set_b)
        jacc = round(len(shared) / union_n, 4) if union_n > 0 else 0.0
        cannib = jacc >= float(threshold)
        rec = "Consolidate competing pages or differentiate search intent." if cannib else "Distinct SERP intent."
        return CannibalizationReport(query_a, query_b, jacc, shared, cannib, rec)
