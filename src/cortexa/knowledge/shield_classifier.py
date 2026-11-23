# File: E:\Cortexa\src\cortexa\knowledge\shield_classifier.py
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from cortexa.contracts.models import TransportTier


@dataclass
class ShieldVerdict:
    is_challenged: bool
    primary_vendor: str                  # cloudflare | datadome | akamai | kasada | perimeterx | generic_waf | none
    detected_vendors: List[str] = field(default_factory=list)
    recommended_tier: TransportTier = TransportTier.T1_HTTP
    requires_browser_solve: bool = False

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["recommended_tier"] = self.recommended_tier.value
        return d


class WAFShieldClassifier:
    """Detects Cloudflare, DataDome, Akamai, Kasada, and PerimeterX challenges from HTTP headers & HTML."""

    JS_SOLVE_MARKERS = (
        "cf-turnstile",
        "cdn-cgi/challenge-platform",
        "just a moment...",
        "attention required! | cloudflare",
        "captcha-delivery.com",
        "datadome.co/captcha",
        "px-captcha",
        "_pxcaptcha",
        "kpsdk",
        "_abck",
    )

    def inspect_response(
        self,
        status_code: int,
        headers: Optional[Dict[str, str]] = None,
        body: str = "",
    ) -> ShieldVerdict:
        hdrs = {str(k).lower(): str(v).lower() for k, v in (headers or {}).items()}
        body_low = str(body or "").lower()

        detected: List[str] = []

        # cloudflare
        if (
            "cf-mitigated" in hdrs
            or "cloudflare" in hdrs.get("server", "")
            or "cf-ray" in hdrs
            or "cf-turnstile" in body_low
            or "cdn-cgi/challenge-platform" in body_low
            or "just a moment..." in body_low
            or "attention required! | cloudflare" in body_low
        ):
            detected.append("cloudflare")

        # datadome
        if (
            "x-datadome" in hdrs
            or "datadome" in hdrs.get("set-cookie", "")
            or "captcha-delivery.com" in body_low
            or "datadome.co/captcha" in body_low
        ):
            detected.append("datadome")

        # kasada
        if (
            "x-kpsdk-ct" in hdrs
            or "x-kpsdk-cd" in hdrs
            or "kpsdk" in body_low
        ):
            detected.append("kasada")

        # akamai
        if (
            "akamai" in hdrs.get("server", "")
            or "_abck" in body_low
            or "ak_bmsc" in hdrs.get("set-cookie", "")
        ):
            detected.append("akamai")

        # perimeterx
        if (
            "px-captcha" in body_low
            or "_pxcaptcha" in body_low
            or "perimeterx" in body_low
        ):
            detected.append("perimeterx")

        has_js_challenge = (
            any(m in body_low for m in self.JS_SOLVE_MARKERS)
            or hdrs.get("cf-mitigated") == "challenge"
            or "x-datadome" in hdrs
            or "x-kpsdk-ct" in hdrs
        )

        is_challenged = bool(status_code in (401, 403, 429, 503) or has_js_challenge)

        if not is_challenged:
            return ShieldVerdict(
                is_challenged=False,
                primary_vendor="none",
                detected_vendors=[],
                recommended_tier=TransportTier.T1_HTTP,
                requires_browser_solve=False,
            )

        primary = detected[0] if detected else "generic_waf"

        if has_js_challenge:
            return ShieldVerdict(
                is_challenged=True,
                primary_vendor=primary,
                detected_vendors=detected,
                recommended_tier=TransportTier.T3_STEALTH_BROWSER,
                requires_browser_solve=True,
            )

        return ShieldVerdict(
            is_challenged=True,
            primary_vendor=primary,
            detected_vendors=detected,
            recommended_tier=TransportTier.T2_JA4_TLS,
            requires_browser_solve=False,
        )

