"""W3C IndexedDB Object-Store, localStorage & sessionStorage State Harvester and Hydrator."""

from __future__ import annotations





from dataclasses import dataclass, field

import json

import logging

from typing import Any, Dict, List


_logger = logging.getLogger(__name__)









@dataclass(frozen=True)

class BrowserStorageDump:

    origin: str

    local_storage: Dict[str, str] = field(default_factory=dict)

    session_storage: Dict[str, str] = field(default_factory=dict)

    indexeddb_stores: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)









class IndexedDBStorageHarvester:

    """Harvests and hydrates W3C IndexedDB object stores, localStorage, and sessionStorage state."""





    @staticmethod

    def build_extraction_js() -> str:

        return """

(async () => {

    const ls = {};

    for (let i = 0; i < localStorage.length; i++) {

        const k = localStorage.key(i);

        ls[k] = localStorage.getItem(k);

    }

    const ss = {};

    for (let i = 0; i < sessionStorage.length; i++) {

        const k = sessionStorage.key(i);

        ss[k] = sessionStorage.getItem(k);

    }

    const idb = {};

    if (window.indexedDB && indexedDB.databases) {

        const dbs = await indexedDB.databases();

        for (const dbInfo of dbs) {

            if (!dbInfo.name) continue;

            await new Promise((resolve) => {

                const req = indexedDB.open(dbInfo.name);

                req.onsuccess = () => {

                    const db = req.result;

                    const names = Array.from(db.objectStoreNames);

                    if (!names.length) { db.close(); return resolve(); }

                    const tx = db.transaction(names, "readonly");

                    let pending = names.length;

                    for (const stName of names) {

                        const getReq = tx.objectStore(stName).getAll();

                        getReq.onsuccess = () => {

                            idb[`${dbInfo.name}.${stName}`] = getReq.result || [];

                            if (--pending === 0) { db.close(); resolve(); }

                        };

                        getReq.onerror = () => { if (--pending === 0) { db.close(); resolve(); } };

                    }

                };

                req.onerror = () => resolve();

            });

        }

    }

    return { origin: window.location.origin, local_storage: ls, session_storage: ss, indexeddb_stores: idb };

})();

""".strip()





    @staticmethod

    def extract_embedded_json_records(dump: BrowserStorageDump) -> List[Dict[str, Any]]:

        records: List[Dict[str, Any]] = []

        for _, rows in sorted(dump.indexeddb_stores.items()):

            for r in rows:

                if isinstance(r, dict):

                    records.append(r)

        for key, raw_val in sorted(dump.local_storage.items()):

            try:

                parsed = json.loads(raw_val)

                if isinstance(parsed, dict):

                    records.append({"_source_key": key, **parsed})

                elif isinstance(parsed, list):

                    for item in parsed:

                        if isinstance(item, dict):

                            records.append({"_source_key": key, **item})

            except (json.JSONDecodeError, ValueError, TypeError) as exc:

                _logger.debug("Skipping non-JSON localStorage key %s: %s", key, exc)

                continue

        return records





    @staticmethod

    def build_hydration_js(dump: BrowserStorageDump) -> str:

        ls_json = json.dumps(dump.local_storage, sort_keys=True)

        ss_json = json.dumps(dump.session_storage, sort_keys=True)

        return f"""

(() => {{

    const ls = {ls_json};

    for (const [k, v] of Object.entries(ls)) localStorage.setItem(k, v);

    const ss = {ss_json};

    for (const [k, v] of Object.entries(ss)) sessionStorage.setItem(k, v);

}})();

""".strip()

    async def execute_on_page(self, page: Any) -> BrowserStorageDump:

        """Evaluate real W3C storage extraction script against a live Playwright/browser page."""

        raw = await page.evaluate(self.build_extraction_js())

        if not isinstance(raw, dict):

            return BrowserStorageDump(origin="")

        return BrowserStorageDump(

            origin=str(raw.get("origin", "")),

            local_storage={str(k): str(v) for k, v in (raw.get("local_storage") or {}).items()},

            session_storage={str(k): str(v) for k, v in (raw.get("session_storage") or {}).items()},

            indexeddb_stores={

                str(k): list(v) if isinstance(v, list) else []

                for k, v in (raw.get("indexeddb_stores") or {}).items()

            },

        )
