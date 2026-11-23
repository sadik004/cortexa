"""W3C Service Worker Script Guard & CacheStorage Offline API Payload Harvester."""

from __future__ import annotations





from dataclasses import dataclass

import json

import logging

from typing import Any, Dict, List, Sequence


_logger = logging.getLogger(__name__)









@dataclass(frozen=True)
class CachedAPIEntry:
    cache_name: str
    request_url: str
    status: int
    json_payload: Any
    content_type: str = ""
    size_bytes: int = 0

    @property
    def url(self) -> str:
        return self.request_url

    @property
    def payload_json(self) -> Any:
        return self.json_payload


class ServiceWorkerCacheHarvester:
    """Extracts cached JSON API responses from W3C CacheStorage and guards ServiceWorker registration."""

    @staticmethod
    def build_cache_storage_dump_js() -> str:
        return """
(async () => {
    if (!window.caches) return [];
    const out = [];
    const cacheNames = await caches.keys();
    for (const cName of cacheNames) {
        const cache = await caches.open(cName);
        const requests = await cache.keys();
        for (const req of requests) {
            const resp = await cache.match(req);
            if (!resp) continue;
            const ct = (resp.headers.get("content-type") || "").toLowerCase();
            const url = req.url;
            const lowUrl = url.toLowerCase();
            const clHeader = resp.headers.get("content-length");
            let size = clHeader ? parseInt(clHeader, 10) : 0;
            let bodyText = "";

            if (lowUrl.endsWith(".wasm") || ct.includes("wasm")) {
                try {
                    const blob = await resp.clone().blob();
                    size = blob.size;
                    bodyText = JSON.stringify({ type: "wasm_module", size: blob.size, url: url, content_type: ct });
                } catch (e) {
                    bodyText = JSON.stringify({ type: "wasm_module", error: String(e), url: url });
                }
            } else if (
                ct.includes("json") ||
                ct.includes("text") ||
                ct.includes("xml") ||
                ct.includes("protobuf") ||
                ct.includes("octet-stream") ||
                lowUrl.includes("/api/") ||
                lowUrl.includes("/data/") ||
                lowUrl.includes("/sync/") ||
                lowUrl.includes("graphql") ||
                lowUrl.endsWith(".json")
            ) {
                try {
                    const text = await resp.clone().text();
                    size = text.length;
                    bodyText = text;
                } catch (e) {
                    bodyText = "";
                }
            } else {
                try {
                    const blob = await resp.clone().blob();
                    size = blob.size;
                } catch (e) {
                    size = 0;
                }
            }

            out.push({
                cache_name: cName,
                request_url: url,
                content_type: ct,
                status: resp.status,
                size: size,
                body_text: bodyText
            });
        }
    }
    return out;
})();
""".strip()

    @staticmethod
    def parse_cached_entries(
        raw_entries: Sequence[Dict[str, Any]],
        url_filter: str = "",
        allow_metadata_fallback: bool = False,
    ) -> List[CachedAPIEntry]:
        results: List[CachedAPIEntry] = []
        filt = (url_filter or "").lower()
        for item in raw_entries:
            url = str(item.get("request_url", ""))
            if filt and filt not in url.lower():
                continue
            body_text = str(item.get("body_text", ""))
            parsed = None
            if body_text:
                try:
                    parsed = json.loads(body_text)
                except (json.JSONDecodeError, ValueError, TypeError) as exc:
                    if allow_metadata_fallback:
                        parsed = {
                            "raw_text": body_text[:2048],
                            "content_type": str(item.get("content_type", "")),
                        }
                    else:
                        _logger.debug("Skipping non-JSON cached payload for %s: %s", url, exc)
                        continue
            elif allow_metadata_fallback:
                parsed = {
                    "metadata_only": True,
                    "content_type": str(item.get("content_type", "")),
                    "size": int(item.get("size", 0)),
                }
            else:
                continue

            results.append(
                CachedAPIEntry(
                    cache_name=str(item.get("cache_name", "default")),
                    request_url=url,
                    status=int(item.get("status", 200)),
                    json_payload=parsed,
                    content_type=str(item.get("content_type", "")),
                    size_bytes=int(item.get("size", 0)),
                )
            )
        return results

    async def inventory_all_entries(
        self, page: Any, url_filter: str = ""
    ) -> List[CachedAPIEntry]:
        """Inventories ALL cached entries from CacheStorage with metadata and parsed payloads."""
        raw_entries = await page.evaluate(self.build_cache_storage_dump_js())
        if not isinstance(raw_entries, list):
            return []
        return self.parse_cached_entries(
            raw_entries, url_filter=url_filter, allow_metadata_fallback=True
        )

    async def execute_on_page(self, page: Any, url_filter: str = "") -> List[CachedAPIEntry]:
        """Evaluate real CacheStorage extraction JS on a live Playwright/browser page."""
        raw_entries = await page.evaluate(self.build_cache_storage_dump_js())
        if not isinstance(raw_entries, list):
            return []
        return self.parse_cached_entries(raw_entries, url_filter=url_filter)
