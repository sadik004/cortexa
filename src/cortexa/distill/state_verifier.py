"""SSR-vs-CSR Hydration Rendering Drift Auditor & DOM State Transition Verifier."""
from __future__ import annotations

import re
from typing import Any, Dict, Optional, Tuple


class CSRRenderingAndStateVerifier:
    """Audits SSR vs CSR client-side rendering drift and verifies post-action DOM state transitions."""

    def __init__(self, drift_threshold: float = 0.35) -> None:
        self.drift_threshold = float(drift_threshold)

    @staticmethod
    def _extract_visible_metrics(html: str) -> Tuple[int, int]:
        """Extract visible text length and anchor link count after stripping scripts/styles."""
        cleaned = re.sub(r"<(script|style|noscript)\b[^>]*>.*?</\1>", " ", html or "", flags=re.I | re.S)
        links = len(re.findall(r"<a\b[^>]+href=", cleaned, flags=re.I))
        text = " ".join(re.sub(r"<[^>]+>", " ", cleaned).split())
        return (len(text), links)

    def audit_rendering_drift(self, ssr_html: str, csr_html: str) -> Dict[str, Any]:
        """Audit text and link growth between static SSR HTML and dynamic CSR DOM."""
        ssr_chars, ssr_links = self._extract_visible_metrics(ssr_html)
        csr_chars, csr_links = self._extract_visible_metrics(csr_html)
        drift_ratio = round(max(0.0, float(csr_chars - ssr_chars)) / max(1, csr_chars), 4)
        link_delta = max(0, csr_links - ssr_links)
        needs_browser = drift_ratio >= self.drift_threshold or link_delta >= 5

        return {
            "ssr_char_count": ssr_chars,
            "csr_char_count": csr_chars,
            "ssr_link_count": ssr_links,
            "csr_link_count": csr_links,
            "char_drift_ratio": drift_ratio,
            "requires_browser_tier": needs_browser,
            "recommended_tier": "TIER_3_BROWSER" if needs_browser else "TIER_1_OR_2_HTTP",
        }

    def verify_state_transition(
        self,
        before_state: Dict[str, Any],
        after_state: Dict[str, Any],
        *,
        expected_url_contains: Optional[str] = None,
        expected_text_contains: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Verify that browser state changed after an action and satisfies expected invariants."""
        changed = before_state != after_state
        actual_url = str(after_state.get("url", ""))
        actual_text = str(after_state.get("text", ""))
        url_ok = (expected_url_contains is None) or (expected_url_contains.lower() in actual_url.lower())
        text_ok = (expected_text_contains is None) or (expected_text_contains.lower() in actual_text.lower())

        return {
            "verified": bool(changed and url_ok and text_ok),
            "state_changed": changed,
            "url_matched": url_ok,
            "text_matched": text_ok,
        }

