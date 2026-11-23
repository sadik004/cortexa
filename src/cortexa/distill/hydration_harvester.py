"""Zero-DOM SSR/CSR Hydration State, W3C JSON-LD 1.1, and Passive API Harvester."""
from __future__ import annotations


import json
import logging
import re
from typing import Any, Dict, List

_logger = logging.getLogger(__name__)




class ZeroDOMHydrationHarvester:
    """Extracts structured JSON state directly from SSR/CSR hydration scripts and JSON-LD blocks."""


    NEXT_DATA_RE = re.compile(
        r"""<script[^>]+id=["']__NEXT_DATA__["'][^>]*>(.*?)</script>""",
        re.IGNORECASE | re.DOTALL,
    )
    NEXT_RSC_RE = re.compile(
        r"""self\.__next_f\.push\x28\s*\x5b\s*\d+\s*,\s*("(?:\\.|[^"\x5c])*")\s*\x5d\s*\x29""",
        re.DOTALL,
    )
    WINDOW_STATE_RE = re.compile(
        r"""window\.(?:__INITIAL_STATE__|__NUXT__|__APOLLO_STATE__|__remixContext|__PRELOADED_STATE__)\s*=\s*(\{.*?\})\s*;?\s*</script>""",
        re.DOTALL,
    )
    JSON_LD_RE = re.compile(
        r"""<script[^>]+type=["']application/ld\+json["'][^>]*>(.*?)</script>""",
        re.IGNORECASE | re.DOTALL,
    )
    OG_META_RE = re.compile(
        r"""<meta[^>]+property=["'](og:[a-zA-Z0-9_:-]+)["'][^>]+content=["']([^"']*)["']""",
        re.IGNORECASE,
    )
    API_ENDPOINT_RE = re.compile(
        r"""["']((?:https?://[^"']+)?/(?:api|graphql|v1|v2|v3)(?:/[a-zA-Z0-9_./?-]+)?)["']"""
    )


    def harvest(self, html: str) -> Dict[str, Any]:
        # [AI_SLOT_START: HARVEST_SSR_HYDRATION_AND_JSONLD]
        result: Dict[str, Any] = {
            "next_data": None,
            "next_rsc_chunks": [],
            "window_state": None,
            "json_ld": [],
            "open_graph": {},
            "discovered_api_endpoints": [],
            "has_structured_payload": False,
        }
        if not html:
            return result


        m_next = self.NEXT_DATA_RE.search(html)
        if m_next:
            try:
                result["next_data"] = json.loads(m_next.group(1).strip())
                result["has_structured_payload"] = True
            except Exception:
                result["next_data"] = None


        for m_rsc in self.NEXT_RSC_RE.finditer(html):
            try:
                decoded = json.loads(m_rsc.group(1))
                if isinstance(decoded, str):
                    for line in decoded.splitlines():
                        if ":" in line:
                            _, payload = line.split(":", 1)
                            payload = payload.strip()
                            if payload.startswith(("{", "[")):
                                try:
                                    result["next_rsc_chunks"].append(json.loads(payload))
                                    result["has_structured_payload"] = True
                                except (json.JSONDecodeError, ValueError, TypeError) as exc:
                                    _logger.debug("Skipping malformed RSC JSON line: %s", exc)
                                    continue
            except (json.JSONDecodeError, ValueError, TypeError) as exc:
                _logger.debug("Skipping malformed RSC chunk: %s", exc)
                continue


        m_win = self.WINDOW_STATE_RE.search(html)
        if m_win:
            try:
                result["window_state"] = json.loads(m_win.group(1).strip())
                result["has_structured_payload"] = True
            except Exception:
                result["window_state"] = None


        for m_ld in self.JSON_LD_RE.finditer(html):
            raw_ld = m_ld.group(1).strip()
            if not raw_ld:
                continue
            try:
                parsed_ld = json.loads(raw_ld)
                if isinstance(parsed_ld, list):
                    result["json_ld"].extend(parsed_ld)
                else:
                    result["json_ld"].append(parsed_ld)
                result["has_structured_payload"] = True
            except (json.JSONDecodeError, ValueError, TypeError) as exc:
                _logger.debug("Skipping malformed JSON-LD block: %s", exc)
                continue


        for m_og in self.OG_META_RE.finditer(html):
            result["open_graph"][m_og.group(1).lower()] = m_og.group(2)
        if result["open_graph"]:
            result["has_structured_payload"] = True


        seen_apis: List[str] = []
        for m_api in self.API_ENDPOINT_RE.finditer(html):
            ep = m_api.group(1)
            if ep not in seen_apis:
                seen_apis.append(ep)
        result["discovered_api_endpoints"] = seen_apis
        return result
        # [AI_SLOT_END: HARVEST_SSR_HYDRATION_AND_JSONLD]
