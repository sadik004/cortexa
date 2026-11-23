from __future__ import annotations





from dataclasses import dataclass

from typing import Literal

from pydantic import BaseModel





@dataclass

class RoutingDecision:

    tier: Literal["TIER_0_JA4_FAST", "TIER_3_HEAVY_BROWSER"]

    reason: str

    target_url: str





class SmartAcquisitionRouter:

    """Routes requests optimistically to Tier-0 JA4 HTTP fast-path and escalates to Tier-3 heavy browser on WAF/interstitial signals."""





    def __init__(self) -> None:

        self._challenge_tokens = (

            "cf-turnstile",

            "datadome",

            "challenge-platform",

            "just a moment",

            "_cf_chl_opt",

            "perimeterx",

            "kasada",

        )





    def evaluate_url(self, url: str) -> RoutingDecision:

        # [AI_SLOT_START: EVALUATE_PREFLIGHT_URL_ROUTE]

        low = url.lower()

        if low.endswith((".json", ".xml", ".rss", ".csv")) or "/api/" in low or "/graphql" in low:

            return RoutingDecision(

                tier="TIER_0_JA4_FAST",

                reason="STATIC_OR_API_FASTPATH",

                target_url=url,

            )

        return RoutingDecision(

            tier="TIER_0_JA4_FAST",

            reason="OPTIMISTIC_JA4_PROBE",

            target_url=url,

        )

        # [AI_SLOT_END: EVALUATE_PREFLIGHT_URL_ROUTE]





    def evaluate_response(self, status_code: int, html_body: str, current_url: str) -> RoutingDecision:

        # [AI_SLOT_START: EVALUATE_RESPONSE_ESCALATION]

        if status_code in (401, 403, 429, 503):

            return RoutingDecision(

                tier="TIER_3_HEAVY_BROWSER",

                reason="SECURITY_CHALLENGE_STATUS",

                target_url=current_url,

            )

        body_low = (html_body or "").lower()

        if any(tok in body_low for tok in self._challenge_tokens):

            return RoutingDecision(

                tier="TIER_3_HEAVY_BROWSER",

                reason="INTERSTITIAL_WAF_DETECTED",

                target_url=current_url,

            )

        return RoutingDecision(

            tier="TIER_0_JA4_FAST",

            reason="PASS_VERIFIED",

            target_url=current_url,

        )

        # [AI_SLOT_END: EVALUATE_RESPONSE_ESCALATION]

class OSNetworkStackSpoofer:

    """Layer-4 TCP/IP socket stack recommender aligning TTL, MTU, MSS, and TCP Window Size with Windows 11 / macOS."""





    @staticmethod

    def get_os_socket_profile(os_family: str = "Windows") -> dict[str, int | str]:

        if os_family.lower().startswith("win"):

            return {"os": "Windows 11", "ip_ttl": 128, "mtu": 1500, "mss": 1460, "tcp_window_size": 64240}

        return {"os": "Linux/macOS", "ip_ttl": 64, "mtu": 1500, "mss": 1460, "tcp_window_size": 65535}





class StrictContextManager:

    """Enforces 1-Proxy = 1-Isolated-BrowserContext lifecycle boundary with soft WebRTC ICE candidate masking."""





    @staticmethod

    def build_context_spec(proxy_url: str | None = None) -> dict[str, object]:

        spec: dict[str, object] = {

            "ignore_https_errors": True,

            "viewport": {"width": 1280, "height": 720},

            "webrtc_relay_only_mask": True,

        }

        if proxy_url:

            spec["proxy"] = {"server": proxy_url}

        return spec
