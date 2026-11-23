"""Pre-Flight Readiness & Header Inspection Auditor."""
from __future__ import annotations

from dataclasses import dataclass, field
import ipaddress
from typing import Dict, List, Optional


PRIVATE_IP_PREFIXES = ("192.168.", "10.", "172.16.", "172.17.", "169.254.", "127.")


def _is_non_public_ip(raw_ip: str) -> bool:
    candidate = str(raw_ip or "").strip().split("%")[0].strip("[]")
    try:
        ip_obj = ipaddress.ip_address(candidate)
        return bool(
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        )
    except ValueError:
        return candidate.startswith(PRIVATE_IP_PREFIXES)


@dataclass(frozen=True)
class StealthProbeInput:
    webdriver_flag: bool = False
    user_agent: str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0"
    webgl_renderer: str = "ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 Direct3D11)"
    worker_renderer_matches: bool = True
    media_device_count: int = 3
    webrtc_local_ips: List[str] = field(default_factory=list)
    cdp_runtime_enabled: bool = False


@dataclass(frozen=True)
class StealthAuditReport:
    trust_score: float
    ready_for_production: bool
    failed_checks: List[str]
    detected_waf_shields: List[str]


class PreFlightSecurityAuditor:
    """Audits browser environment readiness and inspects response headers for gateway signatures."""

    def audit_stealth_state(
        self,
        probe: StealthProbeInput,
        response_headers: Optional[Dict[str, str]] = None,
    ) -> StealthAuditReport:
        failures: List[str] = []
        total_checks = 7

        if probe.webdriver_flag:
            failures.append("NAVIGATOR_WEBDRIVER_EXPOSED")
        if "headless" in probe.user_agent.lower():
            failures.append("HEADLESS_USER_AGENT_LEAK")
        low_gpu = probe.webgl_renderer.lower()
        if "swiftshader" in low_gpu or "llvmpipe" in low_gpu:
            failures.append("SWIFTSHADER_SOFTWARE_GPU_LEAK")
        if not probe.worker_renderer_matches:
            failures.append("WEB_WORKER_GPU_DESYNC")
        if probe.media_device_count <= 0:
            failures.append("EMPTY_MEDIA_DEVICES_FINGERPRINT")
        if any(_is_non_public_ip(ip) for ip in probe.webrtc_local_ips):
            failures.append("WEBRTC_RFC1918_LOCAL_IP_LEAK")
        if probe.cdp_runtime_enabled:
            failures.append("CDP_RUNTIME_ENABLE_LEAK")

        passed = total_checks - len(failures)
        score = round(max(0.0, passed / float(total_checks)), 4)

        wafs: List[str] = []
        hdrs = {k.lower(): v.lower() for k, v in (response_headers or {}).items()}
        if "cf-ray" in hdrs or "cloudflare" in hdrs.get("server", ""):
            wafs.append("cloudflare")
        if "x-datadome" in hdrs or "datadome" in hdrs.get("set-cookie", ""):
            wafs.append("datadome")
        if "x-kpsdk-ct" in hdrs or "kasada" in hdrs.get("server", ""):
            wafs.append("kasada")
        if "akamai" in hdrs.get("server", "") or "_abck" in hdrs.get("set-cookie", ""):
            wafs.append("akamai")

        return StealthAuditReport(
            trust_score=score,
            ready_for_production=(len(failures) == 0),
            failed_checks=failures,
            detected_waf_shields=sorted(set(wafs)),
        )

