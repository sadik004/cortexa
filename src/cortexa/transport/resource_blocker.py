"""Bandwidth-Saving Resource & Tracker Blocker with Anti-Bot Security Script Whitelist."""
from __future__ import annotations

from typing import Any, Dict
from urllib.parse import urlparse

from cortexa.runtime.bandwidth_saver import (
    BLOCKED_TRACKER_DOMAINS as _CANONICAL_TRACKER_DOMAINS,
    PROTECTED_SECURITY_TOKENS as _CANONICAL_SECURITY_TOKENS,
)


class BandwidthResourceBlocker:
    """Blocks non-essential media, fonts, and ad trackers while never blocking WAF/CAPTCHA scripts."""

    SECURITY_WHITELIST_HOSTS = (
        "challenges.cloudflare.com",
        "captcha-delivery.com",
        "hcaptcha.com",
        "recaptcha.net",
        "arkoselabs.com",
        "kasada.io",
        "datadome.co",
        "px-cloud.net",
        "perimeterx.net",
    )
    SECURITY_WHITELIST_TOKENS = _CANONICAL_SECURITY_TOKENS

    BLOCKED_RESOURCE_TYPES = frozenset({"image", "media", "font", "beacon", "csp_report", "imageset"})

    BLOCKED_EXTENSIONS = (
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico",
        ".mp4", ".webm", ".avi", ".mp3", ".wav", ".woff", ".woff2", ".ttf", ".otf",
    )

    BLOCKED_TRACKER_DOMAINS = tuple(
        dict.fromkeys(
            (
                "google-analytics.com",
                "googletagmanager.com",
                "doubleclick.net",
                "connect.facebook.net",
                "analytics.tiktok.com",
                "hotjar.com",
                "segment.io",
                "mixpanel.com",
                "clarity.ms",
                "adservice.google.com",
                *_CANONICAL_TRACKER_DOMAINS,
            )
        )
    )

    ESTIMATED_BYTES_BY_TYPE: Dict[str, int] = {
        "media": 1_500_000,
        "image": 120_000,
        "imageset": 150_000,
        "font": 65_000,
        "beacon": 4_000,
        "tracker": 35_000,
    }

    def __init__(self, allow_images: bool = False) -> None:
        self.allow_images = bool(allow_images)
        self.blocked_count = 0
        self.allowed_count = 0
        self.estimated_bytes_saved = 0

    def should_block(self, url: str, resource_type: str = "document") -> bool:
        """Determines if the network request should be aborted to save bandwidth without breaking WAF scripts."""
        parsed = urlparse(url or "")
        host = (parsed.hostname or "").lower()
        path = (parsed.path or "").lower()
        rtype = (resource_type or "document").lower()

        low_url = (url or "").lower()

        # 1. Anti-Bot / CAPTCHA security challenge whitelist guard (Never block!)
        if (
            any(tok in low_url for tok in self.SECURITY_WHITELIST_TOKENS)
            or any(host == sw or host.endswith(f".{sw}") for sw in self.SECURITY_WHITELIST_HOSTS)
        ):
            self.allowed_count += 1
            return False

        # 2. Known ad & telemetry tracking beacons
        if any(host == td or host.endswith(f".{td}") for td in self.BLOCKED_TRACKER_DOMAINS):
            self.blocked_count += 1
            self.estimated_bytes_saved += self.ESTIMATED_BYTES_BY_TYPE["tracker"]
            return True

        # 3. Heavy media, font, and image resource types
        if rtype in self.BLOCKED_RESOURCE_TYPES:
            if not (self.allow_images and rtype in ("image", "imageset")):
                self.blocked_count += 1
                self.estimated_bytes_saved += self.ESTIMATED_BYTES_BY_TYPE.get(rtype, 50_000)
                return True

        # 4. File extension match
        if path.endswith(self.BLOCKED_EXTENSIONS):
            if not (self.allow_images and path.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"))):
                self.blocked_count += 1
                self.estimated_bytes_saved += 120_000
                return True

        self.allowed_count += 1
        return False

    def summary(self) -> Dict[str, Any]:
        """Returns statistics on blocked requests, allowed requests, and estimated saved bytes."""
        total = self.blocked_count + self.allowed_count
        return {
            "blocked_count": self.blocked_count,
            "allowed_count": self.allowed_count,
            "block_ratio": round(self.blocked_count / total, 4) if total > 0 else 0.0,
            "estimated_bytes_saved": self.estimated_bytes_saved,
        }

