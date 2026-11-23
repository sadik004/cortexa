"""Universal 4-Mode Pagination, Cursor API, Load-More Button & Infinite Scroll State Machine."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
from typing import Any, Dict, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from cortexa.crawler.dedup import canonicalize_url

_REL_NEXT_RE = re.compile(
    r"""<(?:a|link)[^>]+rel=["']next["'][^>]+href=["']([^"']+)["']|"""
    r"""<(?:a|link)[^>]+href=["']([^"']+)["'][^>]+rel=["']next["']""",
    re.IGNORECASE,
)
_NEXT_ANCHOR_RE = re.compile(
    r"""<a[^>]+href=["']([^"'#]+)["'][^>]*>\s*(?:next|next\s*&raquo;|next\s*&gt;|›|»|পরবর্তী)\s*</a>""",
    re.IGNORECASE,
)
_LOAD_MORE_BTN_RE = re.compile(
    r"""<(button|a)([^>]*?)>\s*(load\s+more|show\s+more|view\s+more|more\s+results|see\s+more)\s*</\1>""",
    re.IGNORECASE,
)
_INFINITE_SCROLL_RE = re.compile(
    r"""(data-infinite-scroll|infinite-scroll|IntersectionObserver|hx-trigger=["']revealed["'])""",
    re.IGNORECASE,
)


@dataclass
class PaginationPlan:
    strategy: str  # "CURSOR_API" | "URL_NEXT" | "LOAD_MORE_BUTTON" | "INFINITE_SCROLL" | "NONE"
    next_url: Optional[str] = None
    next_cursor: Optional[str] = None
    button_selector: Optional[str] = None
    scroll_action: Optional[Dict[str, Any]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class UniversalPaginationEngine:
    """Detects and plans pagination transitions across GraphQL/REST JSON, HTML links, buttons, and infinite scroll."""

    def detect(
        self,
        current_url: str,
        html_or_json: str,
        json_payload: Optional[Dict[str, Any]] = None,
    ) -> PaginationPlan:
        # [AI_SLOT_START: DETECT_UNIVERSAL_PAGINATION_PLAN]
        payload = json_payload
        raw = (html_or_json or "").strip()
        if payload is None and raw.startswith("{"):
            try:
                payload = json.loads(raw)
            except Exception:
                payload = None

        if isinstance(payload, dict):
            c_plan = self._detect_json_cursor(current_url, payload)
            if c_plan is not None:
                return c_plan

        m_rel = _REL_NEXT_RE.search(raw)
        if m_rel:
            href = m_rel.group(1) or m_rel.group(2)
            return PaginationPlan("URL_NEXT", next_url=canonicalize_url(href, base_url=current_url), metadata={"source": "rel_next"})

        m_next = _NEXT_ANCHOR_RE.search(raw)
        if m_next:
            return PaginationPlan("URL_NEXT", next_url=canonicalize_url(m_next.group(1), base_url=current_url), metadata={"source": "next_anchor"})

        inc_url = self._detect_incremented_page_link(current_url, raw)
        if inc_url:
            return PaginationPlan("URL_NEXT", next_url=inc_url, metadata={"source": "query_page_increment"})

        m_btn = _LOAD_MORE_BTN_RE.search(raw)
        if m_btn:
            tag = m_btn.group(1).lower()
            attrs_raw = m_btn.group(2)
            btn_id = re.search(r"""id=["']([^"']+)["']""", attrs_raw, re.I)
            btn_cls = re.search(r"""class=["']([^"']+)["']""", attrs_raw, re.I)
            if btn_id:
                sel = f"{tag}#{btn_id.group(1)}"
            elif btn_cls:
                sel = f"{tag}.{btn_cls.group(1).split()[0]}"
            else:
                sel = f"{tag}:has-text('{m_btn.group(3).strip()}')"
            return PaginationPlan("LOAD_MORE_BUTTON", button_selector=sel, metadata={"button_text": m_btn.group(3).strip()})

        if _INFINITE_SCROLL_RE.search(raw):
            return PaginationPlan("INFINITE_SCROLL", scroll_action={"delta_y": 1200, "max_scrolls": 10, "wait_ms": 600})

        return PaginationPlan("NONE")
        # [AI_SLOT_END: DETECT_UNIVERSAL_PAGINATION_PLAN]

    def _detect_json_cursor(self, current_url: str, data: Dict[str, Any]) -> Optional[PaginationPlan]:
        stack = [data]
        while stack:
            cur = stack.pop()
            if "pageInfo" in cur and isinstance(cur["pageInfo"], dict):
                pi = cur["pageInfo"]
                if pi.get("hasNextPage") and pi.get("endCursor"):
                    c_str = str(pi["endCursor"])
                    return PaginationPlan("CURSOR_API", next_cursor=c_str, next_url=self._with_query_param(current_url, "after", c_str))
            for key in ("next_cursor", "nextCursor", "next_page_token", "nextPageToken"):
                if cur.get(key):
                    c_str = str(cur[key])
                    return PaginationPlan("CURSOR_API", next_cursor=c_str, next_url=self._with_query_param(current_url, "cursor", c_str))
            for v in cur.values():
                if isinstance(v, dict):
                    stack.append(v)
        return None

    @staticmethod
    def _with_query_param(url: str, key: str, value: str) -> str:
        parts = urlsplit(url)
        q = dict(parse_qsl(parts.query, keep_blank_values=True))
        q[key] = value
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(q), ""))

    @staticmethod
    def _detect_incremented_page_link(current_url: str, html: str) -> Optional[str]:
        parts = urlsplit(current_url)
        q = dict(parse_qsl(parts.query))
        cur_p = int(q.get("page", "1")) if q.get("page", "1").isdigit() else 1
        target_p = cur_p + 1
        pat = re.compile(rf"""href=["']([^"']*?[?&]page={target_p}(?:[&#"']|$))""", re.I)
        m = pat.search(html)
        if m:
            return canonicalize_url(m.group(1).rstrip("\"'"), base_url=current_url)
        return None

