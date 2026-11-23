"""Tier-0 Passive XHR/Fetch & GraphQL JSON Interceptor with Relay Cursor Pagination Discovery."""
from __future__ import annotations


from dataclasses import dataclass, field
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple




@dataclass
class CapturedJSONEndpoint:
    url: str
    status: int
    data: Any
    extracted_records: List[Dict[str, Any]] = field(default_factory=list)
    has_next_page: bool = False
    end_cursor: Optional[str] = None




class PassiveXHRAndGraphQLSniffer:
    """Captures background JSON/GraphQL responses and extracts records plus pagination cursors."""


    def __init__(self) -> None:
        self.captured_payloads: List[CapturedJSONEndpoint] = []


    @classmethod
    def extract_relay_pagination(cls, payload: Any) -> Tuple[bool, Optional[str]]:
        # [AI_SLOT_START: EXTRACT_RELAY_AND_REST_PAGINATION_CURSOR]
        if isinstance(payload, dict):
            if "pageInfo" in payload and isinstance(payload["pageInfo"], dict):
                pi = payload["pageInfo"]
                has_next = bool(pi.get("hasNextPage", False))
                cursor = pi.get("endCursor")
                return (has_next, str(cursor) if cursor else None)
            if "next_cursor" in payload or "nextPageToken" in payload:
                cur = payload.get("next_cursor") or payload.get("nextPageToken")
                has_more = bool(payload.get("has_more", bool(cur)))
                return (has_more, str(cur) if cur else None)
            for val in payload.values():
                hn, ec = cls.extract_relay_pagination(val)
                if hn or ec is not None:
                    return (hn, ec)
        elif isinstance(payload, list):
            for item in payload:
                hn, ec = cls.extract_relay_pagination(item)
                if hn or ec is not None:
                    return (hn, ec)
        return (False, None)
        # [AI_SLOT_END: EXTRACT_RELAY_AND_REST_PAGINATION_CURSOR]


    @classmethod
    def extract_record_items(cls, payload: Any) -> List[Dict[str, Any]]:
        # [AI_SLOT_START: EXTRACT_PRIMARY_RECORD_ARRAY]
        if isinstance(payload, list):
            return [x for x in payload if isinstance(x, dict)]
        if isinstance(payload, dict):
            if "edges" in payload and isinstance(payload["edges"], list):
                nodes = [
                    e["node"]
                    for e in payload["edges"]
                    if isinstance(e, dict) and isinstance(e.get("node"), dict)
                ]
                if nodes:
                    return nodes
            for key in ("items", "results", "products", "nodes", "records", "data"):
                val = payload.get(key)
                if isinstance(val, list) and val and all(isinstance(x, dict) for x in val):
                    return list(val)
                if isinstance(val, dict):
                    nested = cls.extract_record_items(val)
                    if nested:
                        return nested
            for val in payload.values():
                if isinstance(val, dict):
                    nested = cls.extract_record_items(val)
                    if nested:
                        return nested
        return []
        # [AI_SLOT_END: EXTRACT_PRIMARY_RECORD_ARRAY]


    def record_payload(self, url: str, status: int, raw_or_parsed: Any) -> Optional[CapturedJSONEndpoint]:
        if int(status) < 200 or int(status) >= 300:
            return None
        data = raw_or_parsed
        if isinstance(raw_or_parsed, str):
            try:
                data = json.loads(raw_or_parsed)
            except Exception:
                return None
        records = self.extract_record_items(data)
        has_next, cursor = self.extract_relay_pagination(data)
        entry = CapturedJSONEndpoint(
            url=str(url),
            status=int(status),
            data=data,
            extracted_records=records,
            has_next_page=has_next,
            end_cursor=cursor,
        )
        self.captured_payloads.append(entry)
        return entry


    def filter_endpoints(self, url_patterns: Optional[Sequence[str]] = None) -> List[CapturedJSONEndpoint]:
        if not url_patterns:
            return list(self.captured_payloads)
        return [
            p for p in self.captured_payloads
            if any(pat.lower() in p.url.lower() for pat in url_patterns)
        ]
