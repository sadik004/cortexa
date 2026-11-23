"""Virtualized DOM Grid AG-Grid / React-Window Incremental Scroll Accumulator (TAB 108)."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any, Dict, List, Sequence


@dataclass(frozen=True)
class VirtualScrollProgress:
    total_unique_rows: int
    newly_added: int
    stale_scroll_count: int
    should_continue: bool


class VirtualScrollHarvester:
    """Accumulates and deduplicates dynamically mounted rows across virtualized DOM scroll steps."""

    def __init__(
        self, primary_key_field: Optional[str] = "id", max_stale_scrolls: int = 3
    ) -> None:
        self.primary_key_field = primary_key_field
        self.max_stale_scrolls = max(1, int(max_stale_scrolls))
        self._seen_keys: set[str] = set()
        self._ordered_rows: List[Dict[str, Any]] = []
        self._key_to_index: Dict[str, int] = {}
        self._stale_count = 0

    def _compute_row_key(self, row: Dict[str, Any]) -> str:
        if self.primary_key_field:
            pk = row.get(self.primary_key_field)
            if pk is not None and str(pk).strip():
                return f"pk:{str(pk).strip()}"
        canonical = json.dumps(row, sort_keys=True, separators=(",", ":"), default=str)
        return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def ingest_viewport_batch(
        self, viewport_rows: Sequence[Dict[str, Any]]
    ) -> VirtualScrollProgress:
        added = 0
        for row in viewport_rows:
            key = self._compute_row_key(row)
            if key not in self._seen_keys:
                self._seen_keys.add(key)
                self._key_to_index[key] = len(self._ordered_rows)
                self._ordered_rows.append(dict(row))
                added += 1
            elif self.primary_key_field and key.startswith("pk:"):
                idx = self._key_to_index[key]
                updated = dict(self._ordered_rows[idx])
                updated.update(row)
                self._ordered_rows[idx] = updated

        if added == 0:
            self._stale_count += 1
        else:
            self._stale_count = 0

        cont = self._stale_count < self.max_stale_scrolls
        return VirtualScrollProgress(
            total_unique_rows=len(self._ordered_rows),
            newly_added=added,
            stale_scroll_count=self._stale_count,
            should_continue=cont,
        )

    def get_accumulated_rows(self) -> List[Dict[str, Any]]:
        return list(self._ordered_rows)

    @staticmethod
    def build_container_scroll_script(delta_y: int = 400) -> str:
        """Constructs a client-side JS evaluation script that detects inner virtualized scrollable containers (scrollHeight > clientHeight + overflow-y auto/scroll) and scrolls them, falling back to window.scrollBy."""
        return f"""
(() => {{
    const delta = {int(delta_y)};
    const targets = Array.from(document.querySelectorAll('*')).filter(el => {{
        const sh = el.scrollHeight;
        const ch = el.clientHeight;
        if (sh > ch + 50 && ch > 80) {{
            const style = window.getComputedStyle(el);
            const ofy = style.overflowY;
            return ofy === 'auto' || ofy === 'scroll' || ofy === 'overlay' || el.classList.contains('ag-body-viewport') || el.classList.contains('ag-body-vertical-scroll-viewport');
        }}
        return false;
    }}).sort((a, b) => (b.scrollHeight - b.clientHeight) - (a.scrollHeight - a.clientHeight));

    if (targets.length > 0) {{
        const el = targets[0];
        const prev = el.scrollTop;
        el.scrollTop += delta;
        el.dispatchEvent(new Event('scroll', {{ bubbles: true }}));
        return {{ target: 'container', tag: el.tagName, className: String(el.className).slice(0, 50), prev, current: el.scrollTop }};
    }}
    const prev = window.scrollY;
    window.scrollBy(0, delta);
    return {{ target: 'window', prev, current: window.scrollY }};
}})();
""".strip()
