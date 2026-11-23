"""Proxy IP Reputation, ASN Datacenter Classifier & Pre-Flight Quarantine Filter (TAB 103)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


KNOWN_DATACENTER_ASNS = {
    14061: "DigitalOcean",
    16509: "Amazon AWS",
    14618: "Amazon AWS",
    15169: "Google Cloud",
    24940: "Hetzner Online",
    63949: "Linode / Akamai Cloud",
    16276: "OVHcloud",
}


@dataclass(frozen=True)
class ProxyTelemetryInput:
    proxy_url: str
    asn: int
    isp_name: str = ""
    total_requests: int = 0
    challenged_requests: int = 0
    avg_rtt_ms: float = 120.0


@dataclass(frozen=True)
class ProxyRiskVerdict:
    proxy_url: str
    fraud_score: float
    tier_classification: str  # "RESIDENTIAL_CLEAN" | "DATACENTER_FLAGGED" | "QUARANTINED"
    quarantine_recommended: bool
    reasons: List[str] = field(default_factory=list)


class ProxyFraudScorer:
    """Evaluates proxy ASN reputation, challenge rate, and RTT to quarantine high-risk exit nodes before use."""

    def evaluate_proxy(
        self, inp: ProxyTelemetryInput, quarantine_threshold: float = 0.60
    ) -> ProxyRiskVerdict:
        reasons: List[str] = []
        score = 0.0

        is_dc = int(inp.asn) in KNOWN_DATACENTER_ASNS or any(
            tok in inp.isp_name.lower()
            for tok in ("hosting", "datacenter", "cloud", "vps", "hetzner", "digitalocean")
        )
        if is_dc:
            score += 0.55
            reasons.append("DATACENTER_ASN_DETECTED")

        if inp.total_requests > 0:
            c_rate = min(1.0, max(0.0, inp.challenged_requests / float(inp.total_requests)))
        else:
            c_rate = 0.0
        if c_rate > 0.20:
            reasons.append("ELEVATED_WAF_CHALLENGE_RATE")
        score += 0.30 * c_rate

        if inp.avg_rtt_ms > 1500.0:
            score += 0.15
            reasons.append("EXCESSIVE_PROXY_LATENCY")

        final_score = round(min(1.0, score), 4)
        quarantine = final_score >= quarantine_threshold
        if quarantine:
            tier = "QUARANTINED"
        elif is_dc:
            tier = "DATACENTER_FLAGGED"
        else:
            tier = "RESIDENTIAL_CLEAN"

        return ProxyRiskVerdict(
            proxy_url=inp.proxy_url,
            fraud_score=final_score,
            tier_classification=tier,
            quarantine_recommended=quarantine,
            reasons=reasons,
        )
