"""IETF RFC 9309 /robots.txt, Sitemaps.org XML/.xml.gz & Next.js Instant Site Topology Mapper."""
from __future__ import annotations


from collections import deque
from dataclasses import dataclass
import logging
import re
import zlib

_logger = logging.getLogger(__name__)
from typing import Awaitable, Callable, Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlparse


from cortexa.crawler.dedup import canonicalize_url


_MAX_SITEMAP_BYTES = 50 * 1024 * 1024


def _decompress_gzip_bounded(payload: bytes, source_url: str, max_bytes: int = _MAX_SITEMAP_BYTES) -> bytes:
    """Decompress gzip sitemap bytes with a strict output size cap against zip bombs."""
    decomp = zlib.decompressobj(16 + zlib.MAX_WBITS)
    chunk = decomp.decompress(payload, max_bytes + 1)
    if len(chunk) > max_bytes or decomp.unconsumed_tail:
        raise ValueError(f"Compressed sitemap exceeds {max_bytes} byte safety cap: {source_url}")
    tail = decomp.flush()
    if len(chunk) + len(tail) > max_bytes:
        raise ValueError(f"Compressed sitemap exceeds {max_bytes} byte safety cap: {source_url}")
    return chunk + tail


def _parse_robots_txt_rfc9309(
    robots_text: str,
    target_agent: str = "cortexa",
) -> tuple[List[str], List[Tuple[str, str]]]:
    """Parse RFC 9309 User-agent rule groups and Sitemap directives for the target crawler."""
    sitemaps: List[str] = []
    groups: List[Tuple[List[str], List[Tuple[str, str]]]] = []
    current_agents: List[str] = []
    current_rules: List[Tuple[str, str]] = []
    in_rules = False

    def _flush_group() -> None:
        nonlocal current_agents, current_rules, in_rules
        if current_agents:
            groups.append((current_agents, current_rules))
        current_agents = []
        current_rules = []
        in_rules = False

    for raw_line in robots_text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            _flush_group()
            continue
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        key_l = key.strip().lower()
        val_s = val.strip()
        if key_l == "sitemap":
            if val_s:
                sitemaps.append(val_s)
        elif key_l == "user-agent":
            if in_rules:
                _flush_group()
            if val_s:
                current_agents.append(val_s.lower())
        elif key_l in ("disallow", "allow"):
            if current_agents:
                in_rules = True
                if val_s:
                    current_rules.append((key_l, val_s))

    _flush_group()

    agent_l = target_agent.lower()
    specific_rules: List[Tuple[str, str]] = []
    wildcard_rules: List[Tuple[str, str]] = []
    for agents, rules in groups:
        if any(a == agent_l or (a != "*" and agent_l.startswith(a)) for a in agents):
            specific_rules.extend(rules)
        elif "*" in agents:
            wildcard_rules.extend(rules)

    active_rules = specific_rules if specific_rules else wildcard_rules
    return sitemaps, active_rules


def _is_path_allowed_rfc9309(path: str, rules: List[Tuple[str, str]]) -> bool:
    """Evaluate RFC 9309 longest-match precedence between Allow and Disallow directives."""
    best_len = -1
    best_allow = True
    for directive, pattern in rules:
        if path.startswith(pattern):
            pat_len = len(pattern)
            if pat_len > best_len or (pat_len == best_len and directive == "allow"):
                best_len = pat_len
                best_allow = (directive == "allow")
    return best_allow




_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.IGNORECASE)
_HREF_RE = re.compile(r"""<a[^>]+href=["']([^"'#]+)["']""", re.IGNORECASE)
_NEXT_ROUTES_RE = re.compile(r"sortedPages\s*:\s*\x5b(.*?)\x5d", re.DOTALL)




@dataclass
class MappedUrl:
    url: str
    source: str  # "sitemap" | "html_link" | "js_manifest"
    priority_score: float = 1.0




class InstantSiteMapper:
    """Sub-second `/map` site topology discovery engine compliant with RFC 9309 and Sitemaps.org 0.9."""


    def __init__(
        self,
        fetcher: Callable[[str], Awaitable[Tuple[int, bytes, Dict[str, str]]]],
    ) -> None:
        self._fetcher = fetcher


    async def map_site(
        self,
        base_url: str,
        search_query: Optional[str] = None,
        max_urls: int = 5000,
    ) -> List[MappedUrl]:
        # [AI_SLOT_START: MAP_SITE_TOPOLOGY_RFC9309_AND_SITEMAPS]
        parsed_base = urlparse(base_url)
        root_origin = f"{parsed_base.scheme or 'https'}://{parsed_base.netloc}"
        target_host = (parsed_base.hostname or "").lower()


        discovered: Dict[str, MappedUrl] = {}
        robot_rules: List[Tuple[str, str]] = []
        sitemap_urls: List[str] = [urljoin(root_origin, "/sitemap.xml")]


        st_rob, rob_bytes, _ = await self._fetcher(urljoin(root_origin, "/robots.txt"))
        if st_rob == 200 and rob_bytes:
            rob_sitemaps, robot_rules = _parse_robots_txt_rfc9309(
                rob_bytes.decode("utf-8", errors="ignore"),
                target_agent="cortexa",
            )
            for sm in reversed(rob_sitemaps):
                if sm and sm not in sitemap_urls:
                    sitemap_urls.insert(0, sm)


        visited_sm: Set[str] = set()
        queue: deque[str] = deque(sitemap_urls)
        while queue and len(discovered) < max_urls:
            sm_url = queue.popleft()
            if sm_url in visited_sm:
                continue
            visited_sm.add(sm_url)


            st, body_bytes, _ = await self._fetcher(sm_url)
            if st != 200 or not body_bytes:
                continue
            if sm_url.endswith(".gz") or body_bytes[:2] == b"\x1f\x8b":
                try:
                    body_bytes = _decompress_gzip_bounded(body_bytes, sm_url)
                except (zlib.error, OSError, EOFError, ValueError) as exc:
                    _logger.warning("Skipping corrupt or oversized gzip sitemap %s: %s", sm_url, exc)
                    continue
            xml_text = body_bytes.decode("utf-8", errors="ignore")
            for m_loc in _LOC_RE.finditer(xml_text):
                loc = m_loc.group(1).strip()
                if loc.endswith((".xml", ".xml.gz")) and "sitemap" in loc.lower():
                    if loc not in visited_sm:
                        queue.append(loc)
                else:
                    self._add_candidate(discovered, loc, root_origin, target_host, "sitemap", robot_rules, search_query)


        st_home, home_bytes, _ = await self._fetcher(base_url)
        if st_home == 200 and home_bytes:
            home_html = home_bytes.decode("utf-8", errors="ignore")
            for m_href in _HREF_RE.finditer(home_html):
                self._add_candidate(discovered, m_href.group(1), base_url, target_host, "html_link", robot_rules, search_query)
            for m_routes in _NEXT_ROUTES_RE.finditer(home_html):
                for route in re.findall(r"""["'](/[^"']*?)["']""", m_routes.group(1)):
                    if not route.startswith("/_") and "[" not in route:
                        self._add_candidate(discovered, urljoin(root_origin, route), root_origin, target_host, "js_manifest", robot_rules, search_query)


        results = sorted(discovered.values(), key=lambda item: (-item.priority_score, item.url))
        return results[:max_urls]
        # [AI_SLOT_END: MAP_SITE_TOPOLOGY_RFC9309_AND_SITEMAPS]


    @staticmethod
    def _add_candidate(
        discovered: Dict[str, MappedUrl],
        raw_url: str,
        base_url: str,
        target_host: str,
        source: str,
        disallowed: List[Tuple[str, str]] | List[str],
        query: Optional[str],
    ) -> None:
        if raw_url.startswith(("javascript:", "mailto:", "tel:")):
            return
        canon = canonicalize_url(raw_url, base_url=base_url)
        parsed = urlparse(canon)
        if (parsed.hostname or "").lower() != target_host:
            return
        if disallowed:
            if isinstance(disallowed[0], tuple):
                if not _is_path_allowed_rfc9309(parsed.path, disallowed):  # type: ignore[arg-type]
                    return
            elif any(parsed.path.startswith(str(p)) for p in disallowed):
                return
        if canon in discovered:
            return


        score = 1.3 if source == "sitemap" else (1.2 if source == "js_manifest" else 1.0)
        if query:
            q_tokens = re.findall(r"[a-z0-9]+", query.lower())
            url_l = canon.lower()
            score += sum(1 for tok in q_tokens if tok in url_l) * 1.5
        discovered[canon] = MappedUrl(url=canon, source=source, priority_score=round(score, 3))
