"""Autonomous Marketplace & Agency Client-Hunter + Zero-Pitch Speculative Proof Engine."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence

from cortexa.crawler.dedup import canonicalize_url
from cortexa.infra.file_exporters import StreamingAndPreviewExporter

_URL_RE = re.compile(r"https?://[^\s,;)><\"']+", re.IGNORECASE)
_BUDGET_RE = re.compile(r"\$\s*([0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{1,2})?|[0-9]{2,7}(?:\.[0-9]{1,2})?)")
_HIGH_VALUE_TECH = (
    "cloudflare",
    "turnstile",
    "datadome",
    "n8n",
    "gohighlevel",
    "ghl",
    "hubspot",
    "make.com",
    "clay",
    "apify",
    "playwright",
    "scraping",
    "lead enrichment",
)


@dataclass
class ZeroPitchProofPackage:
    target_url: Optional[str]
    detected_signals: List[str]
    estimated_budget_usd: Decimal
    opportunity_score: float
    total_extracted: int
    visible_rows_count: int
    masked_rows_count: int
    locked_preview_rows: List[Dict[str, Any]]
    closing_pitch_en: str
    retainer_upsell_hook_en: str


def _sanitize_text(val: str, max_len: int = 240) -> str:
    cleaned = re.sub(r"[\x00-\x1f\x7f<>]+", " ", str(val or ""))
    return " ".join(cleaned.split())[:max_len]


class ZeroPitchClientHunterEngine:
    """Finds high-intent marketplace jobs/agencies and builds instant Proof-of-Value locked sample pitches."""

    def analyze_opportunity(self, job_or_agency_text: str) -> Dict[str, Any]:
        # [AI_SLOT_START: ANALYZE_MARKETPLACE_AND_AGENCY_OPPORTUNITY]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Extract first target URL via `_URL_RE`, budget via `_BUDGET_RE`, and matched keywords from `_HIGH_VALUE_TECH`.
        # 2. Compute `opportunity_score = round(1.0 + len(signals)*2.0 + (3.0 if target_url else 0.0) + min(4.0, budget/250.0), 2)`.
        txt = _sanitize_text(job_or_agency_text or "", max_len=8192)
        raw_urls = [m.group(0).rstrip(".") for m in _URL_RE.finditer(txt)]
        urls = []
        for u in raw_urls:
            cu = canonicalize_url(u)
            if not u.endswith("/") and cu.endswith("/"):
                cu = cu.rstrip("/")
            urls.append(_sanitize_text(cu, max_len=512))
        target_url = urls[0] if urls else None

        m_bud = _BUDGET_RE.search(txt)
        budget_dec = (
            Decimal(m_bud.group(1).replace(",", "")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if m_bud
            else Decimal("0.00")
        )

        txt_low = txt.lower()
        signals = [kw for kw in _HIGH_VALUE_TECH if kw in txt_low]
        score_dec = (
            Decimal("1.0")
            + Decimal(len(signals)) * Decimal("2.0")
            + (Decimal("3.0") if target_url else Decimal("0.0"))
            + min(Decimal("4.0"), budget_dec / Decimal("250"))
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return {
            "target_url": target_url,
            "detected_signals": signals,
            "estimated_budget_usd": budget_dec,
            "opportunity_score": float(score_dec),
        }
        # [AI_SLOT_END: ANALYZE_MARKETPLACE_AND_AGENCY_OPPORTUNITY]

    def build_zero_pitch_proof_package(
        self,
        job_text: str,
        scraped_sample: Sequence[Mapping[str, Any]],
        visible_rows: int = 15,
    ) -> ZeroPitchProofPackage:
        # [AI_SLOT_START: BUILD_ZERO_PITCH_PROOF_OF_VALUE_PACKAGE]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Analyze `job_text` via `self.analyze_opportunity`.
        # 2. Build locked preview rows via `StreamingAndPreviewExporter.generate_locked_client_preview`.
        # 3. Synthesize the 3-line "Already Done" closing pitch and monthly Delta Retainer upsell hook.
        opp = self.analyze_opportunity(job_text)
        bounded_vis = max(0, min(1000, int(visible_rows)))
        preview = StreamingAndPreviewExporter.generate_locked_client_preview(
            scraped_sample,
            visible_rows=bounded_vis,
            max_total_rows=max(bounded_vis, len(scraped_sample)),
        )
        vis_n = sum(1 for r in preview if not r.get("_preview_locked"))
        mask_n = sum(1 for r in preview if r.get("_preview_locked"))
        t_url = _sanitize_text(opp["target_url"] or "your target site", max_len=256)
        tech_str = _sanitize_text(", ".join(opp["detected_signals"][:3]) or "anti-bot", max_len=128)

        if preview:
            pitch = (
                f"Instead of sending a generic proposal, I already bypassed the {tech_str} protection on {t_url} "
                f"and extracted {len(preview)} live records right now. "
                f"Attached are the first {vis_n} complete rows unmasked ({mask_n} rows masked in preview)—"
                f"I can deliver the full dataset and automated webhook pipeline in 15 minutes."
            )
        else:
            pitch = (
                f"Instead of sending a generic proposal, I analyzed the {tech_str} target on {t_url} "
                f"and prepared an extraction readiness blueprint awaiting live sample rows."
            )
        retainer = (
            f"Our Delta Engine is now monitoring {t_url} via ETag + 64-bit SimHash; "
            f"we can stream daily ADDED/MODIFIED records directly into your CRM/n8n/GoHighLevel for $199/mo."
        )
        return ZeroPitchProofPackage(
            target_url=opp["target_url"],
            detected_signals=opp["detected_signals"],
            estimated_budget_usd=opp["estimated_budget_usd"],
            opportunity_score=opp["opportunity_score"],
            total_extracted=len(preview),
            visible_rows_count=vis_n,
            masked_rows_count=mask_n,
            locked_preview_rows=preview,
            closing_pitch_en=pitch,
            retainer_upsell_hook_en=retainer,
        )
        # [AI_SLOT_END: BUILD_ZERO_PITCH_PROOF_OF_VALUE_PACKAGE]

