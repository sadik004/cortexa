# File: E:\Cortexa\src\cortexa\knowledge\web_to_api_compiler.py
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse


@dataclass
class CompiledAPIEndpoint:
    domain: str
    endpoint_name: str
    method: str
    base_url: str
    query_template: Dict[str, str] = field(default_factory=dict)  # e.g. {"q": "{query}", "page": "{page}"}
    required_headers: Dict[str, str] = field(default_factory=dict)
    json_items_path: str = ""                                     # e.g. "data.products"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class AutonomousWebToAPICompiler:
    """Compiles observed XHR/Fetch/GraphQL network calls into reusable, zero-browser API endpoints."""

    SEARCH_KEYS = ("q", "query", "keyword", "search", "term", "k")
    PAGE_KEYS = ("page", "p", "offset", "cursor", "pageNumber")

    @staticmethod
    def _find_items_path(data: Any, current_path: str = "") -> Optional[str]:
        if isinstance(data, list):
            if data and all(isinstance(item, dict) for item in data):
                return current_path or "$"
            return None
        if isinstance(data, dict):
            for k, v in data.items():
                sub_path = f"{current_path}.{k}" if current_path else str(k)
                res = AutonomousWebToAPICompiler._find_items_path(v, sub_path)
                if res is not None:
                    return res
        return None

    def compile_from_captured_call(
        self,
        url: str,
        method: str = "GET",
        request_headers: Optional[Dict[str, str]] = None,
        response_json: Optional[Any] = None,
        endpoint_name: str = "auto_api",
    ) -> CompiledAPIEndpoint:
        parsed = urlparse(url)
        base_url = urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
        qs = parse_qs(parsed.query, keep_blank_values=True)
        q_tmpl: Dict[str, str] = {}
        search_lower = {k.lower() for k in self.SEARCH_KEYS}
        page_lower = {k.lower() for k in self.PAGE_KEYS}
        for k, vals in qs.items():
            kl = k.lower()
            if kl in search_lower:
                q_tmpl[k] = "{query}"
            elif kl in ("offset", "start"):
                q_tmpl[k] = "{offset}"
            elif kl in page_lower:
                q_tmpl[k] = "{page}"
            else:
                q_tmpl[k] = vals[0] if vals else ""

        items_path = self._find_items_path(response_json) if response_json is not None else ""

        return CompiledAPIEndpoint(
            domain=parsed.hostname or "",
            endpoint_name=endpoint_name,
            method=method.upper(),
            base_url=base_url,
            query_template=q_tmpl,
            required_headers=dict(request_headers or {}),
            json_items_path=items_path or "",
        )

    def build_direct_request(
        self,
        endpoint: CompiledAPIEndpoint,
        query: Optional[str] = None,
        page: int = 1,
        extra_params: Optional[Dict[str, Any]] = None,
        page_size: Optional[int] = None,
    ) -> Dict[str, Any]:
        params = dict(endpoint.query_template)
        resolved_size = page_size
        if resolved_size is None:
            for pk, pv in params.items():
                if pk.lower() in ("limit", "per_page", "pagesize", "size") and str(pv).isdigit():
                    resolved_size = max(1, int(pv))
                    break
        if resolved_size is None:
            resolved_size = 20

        for k, v in params.items():
            if v == "{query}":
                params[k] = str(query if query is not None else "")
            elif v == "{offset}" or (v == "{page}" and k.lower() in ("offset", "start")):
                params[k] = str(max(0, (int(page) - 1) * int(resolved_size)))
            elif v == "{page}":
                params[k] = str(page)

        if extra_params:
            for k, v in extra_params.items():
                params[k] = str(v)

        qs = urlencode(params)
        full_url = f"{endpoint.base_url}?{qs}" if qs else endpoint.base_url
        return {
            "method": endpoint.method,
            "url": full_url,
            "headers": dict(endpoint.required_headers),
        }

    def extract_items(self, endpoint: CompiledAPIEndpoint, payload: Any) -> List[Dict[str, Any]]:
        if not payload:
            return []
        if endpoint.json_items_path in ("$", ""):
            if isinstance(payload, list) and all(isinstance(x, dict) for x in payload):
                return payload
            return []
        keys = endpoint.json_items_path.split(".")
        curr = payload
        for k in keys:
            if isinstance(curr, dict) and k in curr:
                curr = curr[k]
            else:
                return []
        if isinstance(curr, list) and all(isinstance(x, dict) for x in curr):
            return curr
        return []

