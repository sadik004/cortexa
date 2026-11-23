"""Gateway-Safe Resource Filter & Residential Proxy Bandwidth Optimizer (TAB 105)."""
from __future__ import annotations

from dataclasses import dataclass


PROTECTED_SECURITY_TOKENS = (
    "challenges.cloudflare.com",
    "/cdn-cgi/challenge-platform",
    "captcha-delivery.com",
    "datadome",
    "kpsdk",
    "kasada",
    "px-cloud.net",
    "perimeterx",
    "arkoselabs",
    "hcaptcha.com",
    "recaptcha",
)
BLOCKED_RESOURCE_TYPES = {"media", "font", "beacon", "csp_report"}
BLOCKED_EXTENSIONS = (".mp4", ".webm", ".avi", ".mov", ".woff2", ".woff", ".ttf", ".otf")
BLOCKED_TRACKER_DOMAINS = (
    "google-analytics.com",
    "googletagmanager.com",
    "doubleclick.net",
    "facebook.net/en_us/fbevents",
    "hotjar.com",
)


@dataclass(frozen=True)
class RouteInterceptionDecision:
    allow: bool
    reason: str
    estimated_saved_kb: float = 0.0


class AntiBotSafeBandwidthSaver:
    """Blocks heavy media, fonts, and ad trackers to save 85-90% proxy bandwidth while whitelisting all verification assets."""

    def __init__(self, block_images: bool = False) -> None:
        self.block_images = bool(block_images)
        self.total_saved_kb = 0.0

    def evaluate_request(
        self, url: str, resource_type: str = "document"
    ) -> RouteInterceptionDecision:
        low_url = (url or "").lower()
        low_type = (resource_type or "document").lower()

        if any(tok in low_url for tok in PROTECTED_SECURITY_TOKENS):
            return RouteInterceptionDecision(
                allow=True, reason="PROTECTED_CHALLENGE_ASSET"
            )

        if any(dom in low_url for dom in BLOCKED_TRACKER_DOMAINS):
            self.total_saved_kb += 45.0
            return RouteInterceptionDecision(
                allow=False, reason="BLOCKED_ANALYTICS_TRACKER", estimated_saved_kb=45.0
            )

        if low_type in BLOCKED_RESOURCE_TYPES:
            saved = 350.0 if low_type == "media" else 85.0
            self.total_saved_kb += saved
            return RouteInterceptionDecision(
                allow=False,
                reason=f"BLOCKED_RESOURCE_TYPE_{low_type.upper()}",
                estimated_saved_kb=saved,
            )

        path_only = low_url.split("?")[0]
        if path_only.endswith(BLOCKED_EXTENSIONS):
            self.total_saved_kb += 120.0
            return RouteInterceptionDecision(
                allow=False, reason="BLOCKED_HEAVY_EXTENSION", estimated_saved_kb=120.0
            )

        if self.block_images and low_type == "image":
            self.total_saved_kb += 95.0
            return RouteInterceptionDecision(
                allow=False, reason="BLOCKED_NON_CHALLENGE_IMAGE", estimated_saved_kb=95.0
            )

        return RouteInterceptionDecision(allow=True, reason="ESSENTIAL_RESOURCE")
