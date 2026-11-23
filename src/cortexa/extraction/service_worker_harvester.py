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

            if (ct.includes("json") || req.url.includes("/api/") || req.url.includes("graphql")) {

                const text = await resp.clone().text();

                out.push({

                    cache_name: cName,

                    request_url: req.url,

                    status: resp.status,

                    body_text: text

                });

            }

        }

    }

    return out;

})();

""".strip()





    @staticmethod

    def parse_cached_entries(

        raw_entries: Sequence[Dict[str, Any]], url_filter: str = ""

    ) -> List[CachedAPIEntry]:

        results: List[CachedAPIEntry] = []

        filt = (url_filter or "").lower()

        for item in raw_entries:

            url = str(item.get("request_url", ""))

            if filt and filt not in url.lower():

                continue

            body_text = str(item.get("body_text", ""))

            try:

                parsed = json.loads(body_text)

            except (json.JSONDecodeError, ValueError, TypeError) as exc:

                _logger.debug("Skipping non-JSON cached payload for %s: %s", url, exc)

                continue

            results.append(

                CachedAPIEntry(

                    cache_name=str(item.get("cache_name", "default")),

                    request_url=url,

                    status=int(item.get("status", 200)),

                    json_payload=parsed,

                )

            )

        return results

    async def execute_on_page(self, page: Any, url_filter: str = "") -> List[CachedAPIEntry]:

        """Evaluate real CacheStorage extraction JS on a live Playwright/browser page."""

        raw_entries = await page.evaluate(self.build_cache_storage_dump_js())

        if not isinstance(raw_entries, list):

            return []

        return self.parse_cached_entries(raw_entries, url_filter=url_filter)
