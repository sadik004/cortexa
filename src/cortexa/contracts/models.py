# File: E:\Cortexa\src\cortexa\contracts\models.py
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple


class TransportTier(str, Enum):
    T0_CACHE = "T0_CACHE"
    T1_HTTP = "T1_HTTP"
    T2_JA4_TLS = "T2_JA4_TLS"
    T3_STEALTH_BROWSER = "T3_STEALTH_BROWSER"


class ResolutionStrategy(str, Enum):
    EXACT = "exact"
    SEMANTIC = "semantic"
    FUZZY = "fuzzy"
    GIOU_VISUAL = "giou_visual"
    TOPOLOGICAL_GRAPH = "topological_graph"
    HEALED = "healed"


@dataclass
class BoundingBox:
    x: float = 0.0
    y: float = 0.0
    width: float = 100.0
    height: float = 30.0

    @property
    def center(self) -> Tuple[float, float]:
        return (float(self.x + self.width / 2.0), float(self.y + self.height / 2.0))

    @property
    def area(self) -> float:
        return max(0.0, float(self.width)) * max(0.0, float(self.height))

    @property
    def as_tuple(self) -> Tuple[float, float, float, float]:
        return (float(self.x), float(self.y), float(self.x + self.width), float(self.y + self.height))

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def model_dump(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DOMElement:
    tag: str = "div"
    text: str = ""
    selector: str = ""
    attributes: Dict[str, Any] = field(default_factory=dict)
    bbox: Optional[BoundingBox] = None
    index: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def model_dump(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ResolutionResult:
    selector: str
    resolved_selector: str
    strategy: ResolutionStrategy = ResolutionStrategy.EXACT
    confidence: float = 1.0
    element: Optional[DOMElement] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["strategy"] = self.strategy.value if isinstance(self.strategy, ResolutionStrategy) else str(self.strategy)
        return d

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


@dataclass
class ExtractionRecord:
    text: str = ""
    href: Optional[str] = None
    url: Optional[str] = None
    attributes: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    page_url: str = ""
    selector: Optional[str] = None
    extracted_at: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        if self.href and not self.url:
            self.url = self.href
        elif self.url and not self.href:
            self.href = self.url

    def get(self, key: str, default: Any = None) -> Any:
        if key in self.attributes:
            return self.attributes[key]
        if key in self.metadata:
            return self.metadata[key]
        return getattr(self, key, default)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def model_dump(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ApiResponse:
    status_code: int
    data: Any
    headers: Dict[str, str] = field(default_factory=dict)
    cached: bool = False
    url: str = ""
    latency_ms: float = 0.0
    etag: Optional[str] = None
    last_modified: Optional[str] = None
    revalidated_304: bool = False
    tier_used: TransportTier = TransportTier.T1_HTTP

    @property
    def ok(self) -> bool:
        return 200 <= int(self.status_code) < 400

    @property
    def text(self) -> str:
        if isinstance(self.data, bytes):
            return self.data.decode("utf-8", errors="replace")
        if isinstance(self.data, str):
            return self.data
        return json.dumps(self.data, ensure_ascii=False)

    def json(self) -> Any:
        if isinstance(self.data, (bytes, str)):
            return json.loads(self.text)
        return self.data

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["tier_used"] = self.tier_used.value if isinstance(self.tier_used, TransportTier) else str(self.tier_used)
        return d

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


@dataclass
class DomainBypassRecipeDTO:
    domain: str
    waf_vendor: str = "none"
    winning_tier: TransportTier = TransportTier.T1_HTTP
    stealth_profile_id: str = "win11_nvidia_rtx4070"
    clearance_cookies: Dict[str, str] = field(default_factory=dict)
    custom_headers: Dict[str, str] = field(default_factory=dict)
    safe_rate_limit_rpm: int = 60
    ewma_rtt_ms: float = 80.0
    success_count: int = 0
    fail_count: int = 0
    lease_expires_at: float = 0.0
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["winning_tier"] = (
            self.winning_tier.value
            if isinstance(self.winning_tier, TransportTier)
            else str(self.winning_tier)
        )
        return d

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


@dataclass
class SitePlaybookDTO:
    playbook_id: str
    domain: str
    url_pattern: str
    field_selectors: Dict[str, str] = field(default_factory=dict)
    healed_selectors: Dict[str, str] = field(default_factory=dict)
    hydration_paths: Dict[str, str] = field(default_factory=dict)
    action_macros: List[Dict[str, Any]] = field(default_factory=list)
    compiled_api_endpoints: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    pagination_rule: Dict[str, Any] = field(default_factory=dict)
    confidence_score: float = 1.0
    tokens_saved_total: int = 0
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def model_dump(self) -> Dict[str, Any]:
        return asdict(self)


class TelemetryKind(str, Enum):
    BEACON = "BEACON"
    HTML_DOCUMENT = "HTML_DOCUMENT"
    CAPI_JSON = "CAPI_JSON"
    OTHER = "OTHER"


class QuarantineReason(str, Enum):
    NONE = "NONE"
    NON_HTML_OR_UNPARSABLE_JSON = "NON_HTML_OR_UNPARSABLE_JSON"
    SOFT_BLOCK_DETECTED = "SOFT_BLOCK_DETECTED"
    SCHEMA_MISMATCH = "SCHEMA_MISMATCH"
    CURRENCY_PARITY_MISMATCH = "CURRENCY_PARITY_MISMATCH"
    OVERSIZED_BODY = "OVERSIZED_BODY"
    QUEUE_OVERFLOW = "QUEUE_OVERFLOW"


@dataclass(frozen=True, slots=True)
class MonetaryAmount:
    value: Decimal
    currency: str

    def to_dict(self) -> Dict[str, Any]:
        return {"value": str(self.value), "currency": self.currency}

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


@dataclass(frozen=True, slots=True)
class NavigationStep:
    step_index: int
    url: str
    ts: float
    status_code: Optional[int] = None
    content_type: Optional[str] = None
    cookies: Tuple[Tuple[str, str], ...] = ()
    storage: Tuple[Tuple[str, str], ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def model_dump(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class TelemetryRecord:
    step_index: int
    url: str
    ts: float
    kind: TelemetryKind
    status_code: int
    content_type: str
    payload: Any = None
    amount: Optional[MonetaryAmount] = None
    truncated: bool = False
    quarantined: bool = False
    quarantine_reason: QuarantineReason = QuarantineReason.NONE

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["kind"] = self.kind.value
        d["quarantine_reason"] = self.quarantine_reason.value
        if self.amount is not None:
            d["amount"] = self.amount.to_dict()
        return d

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


@dataclass(frozen=True, slots=True)
class CapiEvent:
    event_name: str
    event_time: float
    event_id: Optional[str] = None
    amount: Optional[MonetaryAmount] = None
    source_url: Optional[str] = None
    pixel_id: Optional[str] = None
    fbp: Optional[str] = None
    fbc: Optional[str] = None
    action_source: str = "website"

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        if self.amount is not None:
            d["amount"] = self.amount.to_dict()
        return d

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


@dataclass(frozen=True, slots=True)
class DeduplicationAuditReport:
    total_events: int
    unique_events: int
    duplicate_event_ids: Tuple[str, ...]
    missing_event_id_count: int
    currency_mismatches: Tuple[str, ...]
    totals_by_currency: Dict[str, Decimal]
    matched_pixel_capi_ids: Tuple[str, ...] = ()
    unmatched_pixel_ids: Tuple[str, ...] = ()
    unmatched_capi_ids: Tuple[str, ...] = ()
    skewed_event_ids: Tuple[str, ...] = ()
    value_mismatches: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["totals_by_currency"] = {k: str(v) for k, v in self.totals_by_currency.items()}
        return d

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


@dataclass(frozen=True, slots=True)
class GoogleAdsEnhancedAuditReport:
    initial_click_ids: Tuple[Tuple[str, str], ...]
    persisted_click_ids: Tuple[Tuple[str, str], ...]
    lost_click_ids: Tuple[str, ...]
    step_survival: Tuple[Tuple[int, Tuple[str, ...]], ...]
    valid_sha256_fields: Tuple[str, ...]
    invalid_sha256_fields: Tuple[str, ...]
    unhashed_pii_leaks: Tuple[str, ...]
    passed: bool

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def model_dump(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class AdsAuditSummary:
    steps: Tuple[NavigationStep, ...]
    accepted_records: Tuple[TelemetryRecord, ...]
    quarantined_records: Tuple[TelemetryRecord, ...]
    dropped_events_count: int
    truncated_records_count: int
    deduplication: DeduplicationAuditReport
    google_ads: GoogleAdsEnhancedAuditReport
    audited_at_ts: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "steps": [s.to_dict() for s in self.steps],
            "accepted_records": [r.to_dict() for r in self.accepted_records],
            "quarantined_records": [r.to_dict() for r in self.quarantined_records],
            "dropped_events_count": self.dropped_events_count,
            "truncated_records_count": self.truncated_records_count,
            "deduplication": self.deduplication.to_dict(),
            "google_ads": self.google_ads.to_dict(),
            "audited_at_ts": self.audited_at_ts,
        }

    def to_compact_dict(
        self,
        include_records: bool = False,
        include_raw_storage: bool = False,
    ) -> Dict[str, Any]:
        tracking_prefixes = ("_fbp", "_fbc", "_ga", "_gcl_", "gclid", "gbraid", "wbraid", "_ttp")

        def _is_tracking_key(k: str) -> bool:
            kl = k.lower()
            return any(kl == p or kl.startswith(p) or p in kl for p in tracking_prefixes)

        compact_steps: List[Dict[str, Any]] = []
        for s in self.steps:
            sd = s.to_dict()
            if not include_raw_storage:
                sd["cookies"] = [pair for pair in sd.get("cookies", ()) if _is_tracking_key(str(pair[0]))]
                sd["storage"] = [pair for pair in sd.get("storage", ()) if _is_tracking_key(str(pair[0]))]
            compact_steps.append(sd)

        out: Dict[str, Any] = {
            "steps": compact_steps,
            "accepted_records_count": len(self.accepted_records),
            "quarantined_records_count": len(self.quarantined_records),
            "dropped_events_count": self.dropped_events_count,
            "truncated_records_count": self.truncated_records_count,
            "deduplication": self.deduplication.to_dict(),
            "google_ads": self.google_ads.to_dict(),
            "audited_at_ts": self.audited_at_ts,
        }
        if include_records:
            out["accepted_records"] = [r.to_dict() for r in self.accepted_records]
            out["quarantined_records"] = [r.to_dict() for r in self.quarantined_records]
        return out

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


class ExpertDomain(str, Enum):
    ADS_TRACKING = "ads_tracking"
    CAMPAIGN_ROAS = "campaign_roas"
    STEALTH_BROWSER = "stealth_browser"
    N8N_AUTOMATION = "n8n_automation"
    GHL_REVOPS = "ghl_revops"
    BACKEND_ARCH = "backend_arch"
    GENERAL = "general"


class CurriculumStepStatus(str, Enum):
    LOCKED = "LOCKED"
    READY = "READY"
    IN_PROGRESS = "IN_PROGRESS"
    PASSED = "PASSED"


@dataclass(frozen=True, slots=True)
class ExpertOpinion:
    expert_id: str
    role: str
    domain: ExpertDomain
    source_backend: str
    response_text: str
    citations: Tuple[str, ...] = ()
    risk_flags: Tuple[str, ...] = ()
    latency_ms: float = 0.0
    degraded: bool = False
    error_detail: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["domain"] = self.domain.value
        return d

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


@dataclass(frozen=True, slots=True)
class CouncilVerdict:
    question: str
    domain: ExpertDomain
    notebook_id: Optional[str]
    opinions: Tuple[ExpertOpinion, ...]
    agreed_points: Tuple[str, ...]
    red_team_risks: Tuple[str, ...]
    degraded_warnings: Tuple[str, ...]
    recommended_actions: Tuple[str, ...]
    synthesized_markdown: str
    decided_at_ts: float

    def to_dict(self, include_raw_opinions: bool = False) -> Dict[str, Any]:
        if include_raw_opinions:
            opinions_payload = [o.to_dict() for o in self.opinions]
        else:
            opinions_payload = [
                {
                    "expert_id": o.expert_id,
                    "role": o.role,
                    "domain": o.domain.value,
                    "source_backend": o.source_backend,
                    "latency_ms": o.latency_ms,
                    "degraded": o.degraded,
                    "error_detail": o.error_detail,
                    "response_chars": len(o.response_text),
                    "citations": list(o.citations),
                    "risk_flags": list(o.risk_flags),
                }
                for o in self.opinions
            ]
        return {
            "question": self.question,
            "domain": self.domain.value,
            "notebook_id": self.notebook_id,
            "opinions": opinions_payload,
            "agreed_points": list(self.agreed_points),
            "red_team_risks": list(self.red_team_risks),
            "degraded_warnings": list(self.degraded_warnings),
            "recommended_actions": list(self.recommended_actions),
            "synthesized_markdown": self.synthesized_markdown,
            "decided_at_ts": self.decided_at_ts,
        }

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


@dataclass(frozen=True, slots=True)
class CurriculumLevel:
    level_id: str
    domain: ExpertDomain
    title: str
    real_world_target: str
    acceptance_checks: Tuple[str, ...]
    status: CurriculumStepStatus = CurriculumStepStatus.READY
    skill_name: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["domain"] = self.domain.value
        d["status"] = self.status.value
        return d

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


class AuthResolutionLayer(str, Enum):
    """4-layer hybrid authentication waterfall states."""

    API_TOKEN = "API_TOKEN"
    SAVED_BROWSER_SESSION = "SAVED_BROWSER_SESSION"
    ENV_FORM_LOGIN = "ENV_FORM_LOGIN"
    HUMAN_INTERVENTION_REQUIRED = "HUMAN_INTERVENTION_REQUIRED"
    UNAUTHENTICATED = "UNAUTHENTICATED"


class AuthChallengeType(str, Enum):
    """Detected authentication wall or human-verification challenge."""

    NONE = "NONE"
    TWO_FACTOR_OTP = "TWO_FACTOR_OTP"
    CAPTCHA = "CAPTCHA"
    LOGIN_WALL = "LOGIN_WALL"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"


@dataclass(frozen=True, slots=True)
class AuthServiceProfile:
    """Declarative authentication profile for a target service (stores env var NAMES, never raw secrets)."""

    service_name: str
    login_url: str
    api_token_env_vars: Tuple[str, ...] = ()
    username_env_var: str = ""
    password_env_var: str = ""
    username_selector: str = "input[type='email'], input[name='email'], input[name='username']"
    password_selector: str = "input[type='password'], input[name='password']"
    submit_selector: str = "button[type='submit'], input[type='submit']"
    authenticated_url_markers: Tuple[str, ...] = ()
    authenticated_selectors: Tuple[str, ...] = ()
    login_wall_selectors: Tuple[str, ...] = ("input[type='password']",)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def model_dump(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class AuthResolutionResult:
    """Sanitized outcome of HybridAuthSessionManager.resolve_auth (zero raw credentials)."""

    service_name: str
    authenticated: bool
    layer_used: AuthResolutionLayer
    challenge_type: AuthChallengeType = AuthChallengeType.NONE
    requires_human_action: bool = False
    current_url: str = ""
    token_env_var: Optional[str] = None
    token_fingerprint: Optional[str] = None
    sanitized_message: str = ""
    warnings: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["layer_used"] = self.layer_used.value
        d["challenge_type"] = self.challenge_type.value
        return d

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


class ConsentAuditSeverity(str, Enum):
    """GDPR Consent Mode v2 compliance verdict severity."""

    PASS = "PASS"
    WARN = "WARN"
    CRITICAL = "CRITICAL"


class EmqGrade(str, Enum):
    """Meta Event Match Quality (EMQ 0.0-10.0) grading tier."""

    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"


@dataclass(frozen=True, slots=True)
class ConsentPhaseSnapshot:
    """Observed cookies, tracking beacons, and dataLayer consent signals in a single phase."""

    phase: str
    cookies: Tuple[str, ...]
    marketing_cookies: Tuple[str, ...]
    tracking_beacons: Tuple[str, ...]
    gcs_values: Tuple[str, ...] = ()
    gcd_values: Tuple[str, ...] = ()
    consent_default_state: Tuple[Tuple[str, str], ...] = ()
    consent_update_state: Tuple[Tuple[str, str], ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "phase": self.phase,
            "cookies": list(self.cookies),
            "marketing_cookies": list(self.marketing_cookies),
            "tracking_beacons": list(self.tracking_beacons),
            "gcs_values": list(self.gcs_values),
            "gcd_values": list(self.gcd_values),
            "consent_default_state": dict(self.consent_default_state),
            "consent_update_state": dict(self.consent_update_state),
        }

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


@dataclass(frozen=True, slots=True)
class ConsentModeV2AuditReport:
    """Pre-consent vs post-consent GDPR Consent Mode v2 forensic audit report."""

    pre_consent: ConsentPhaseSnapshot
    post_consent: Optional[ConsentPhaseSnapshot]
    consent_button_clicked: bool
    consent_mode_v2_detected: bool
    pre_consent_illegal_cookies: Tuple[str, ...]
    pre_consent_illegal_beacons: Tuple[str, ...]
    post_consent_tracking_activated: bool
    severity: ConsentAuditSeverity
    findings: Tuple[str, ...]
    passed: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pre_consent": self.pre_consent.to_dict(),
            "post_consent": self.post_consent.to_dict() if self.post_consent is not None else None,
            "consent_button_clicked": self.consent_button_clicked,
            "consent_mode_v2_detected": self.consent_mode_v2_detected,
            "pre_consent_illegal_cookies": list(self.pre_consent_illegal_cookies),
            "pre_consent_illegal_beacons": list(self.pre_consent_illegal_beacons),
            "post_consent_tracking_activated": self.post_consent_tracking_activated,
            "severity": self.severity.value,
            "findings": list(self.findings),
            "passed": self.passed,
        }

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


@dataclass(frozen=True, slots=True)
class MetaEmqScoreReport:
    """Weighted deterministic Meta Event Match Quality (EMQ 0.0-10.0) report in Decimal."""

    event_name: str
    score: Decimal
    max_score: Decimal
    grade: EmqGrade
    matched_parameters: Tuple[str, ...]
    missing_high_impact_parameters: Tuple[str, ...]
    unhashed_pii_fields: Tuple[str, ...]
    invalid_hash_fields: Tuple[str, ...]
    parameter_weights_awarded: Tuple[Tuple[str, str], ...]
    findings: Tuple[str, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event_name": self.event_name,
            "score": str(self.score),
            "max_score": str(self.max_score),
            "grade": self.grade.value,
            "matched_parameters": list(self.matched_parameters),
            "missing_high_impact_parameters": list(self.missing_high_impact_parameters),
            "unhashed_pii_fields": list(self.unhashed_pii_fields),
            "invalid_hash_fields": list(self.invalid_hash_fields),
            "parameter_weights_awarded": dict(self.parameter_weights_awarded),
            "findings": list(self.findings),
        }

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


class CampaignFlagType(str, Enum):
    """Deterministic campaign health and spend-efficiency flags."""

    AD_FATIGUE = "AD_FATIGUE"
    LEARNING_LIMITED = "LEARNING_LIMITED"
    WASTED_SPEND_BLEED = "WASTED_SPEND_BLEED"


@dataclass(frozen=True, slots=True)
class CampaignRowAudit:
    """Exact Decimal-computed audit metrics and deterministic flags for one campaign/adset."""

    campaign_id: str
    campaign_name: str
    platform: str
    spend: Decimal
    revenue: Decimal
    impressions: int
    clicks: int
    conversions: Decimal
    weekly_conversions: Decimal
    frequency: Decimal
    ctr: Decimal
    ctr_pct: Decimal
    cpc: Optional[Decimal]
    cpa: Optional[Decimal]
    roas: Decimal
    break_even_roas: Decimal
    break_even_cpa: Optional[Decimal]
    flags: Tuple[CampaignFlagType, ...]
    findings: Tuple[str, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "campaign_id": self.campaign_id,
            "campaign_name": self.campaign_name,
            "platform": self.platform,
            "spend": str(self.spend),
            "revenue": str(self.revenue),
            "impressions": self.impressions,
            "clicks": self.clicks,
            "conversions": str(self.conversions),
            "weekly_conversions": str(self.weekly_conversions),
            "frequency": str(self.frequency),
            "ctr": str(self.ctr),
            "ctr_pct": str(self.ctr_pct),
            "cpc": str(self.cpc) if self.cpc is not None else None,
            "cpa": str(self.cpa) if self.cpa is not None else None,
            "roas": str(self.roas),
            "break_even_roas": str(self.break_even_roas),
            "break_even_cpa": str(self.break_even_cpa) if self.break_even_cpa is not None else None,
            "flags": [f.value for f in self.flags],
            "findings": list(self.findings),
        }

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


@dataclass(frozen=True, slots=True)
class CampaignPortfolioAuditReport:
    """Portfolio-level exact Decimal ROAS, MER, Break-Even CPA, and fatigue audit report."""

    gross_margin: Decimal
    break_even_roas: Decimal
    break_even_cpa: Optional[Decimal]
    total_spend: Decimal
    total_revenue: Decimal
    total_conversions: Decimal
    mer: Decimal
    blended_cpa: Optional[Decimal]
    flagged_count: int
    ad_fatigue_count: int
    learning_limited_count: int
    wasted_spend_bleed_count: int
    wasted_spend_total: Decimal
    read_only_hitl: bool
    rows: Tuple[CampaignRowAudit, ...]
    findings: Tuple[str, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "gross_margin": str(self.gross_margin),
            "break_even_roas": str(self.break_even_roas),
            "break_even_cpa": str(self.break_even_cpa) if self.break_even_cpa is not None else None,
            "total_spend": str(self.total_spend),
            "total_revenue": str(self.total_revenue),
            "total_conversions": str(self.total_conversions),
            "mer": str(self.mer),
            "blended_cpa": str(self.blended_cpa) if self.blended_cpa is not None else None,
            "flagged_count": self.flagged_count,
            "ad_fatigue_count": self.ad_fatigue_count,
            "learning_limited_count": self.learning_limited_count,
            "wasted_spend_bleed_count": self.wasted_spend_bleed_count,
            "wasted_spend_total": str(self.wasted_spend_total),
            "read_only_hitl": self.read_only_hitl,
            "rows": [r.to_dict() for r in self.rows],
            "findings": list(self.findings),
        }

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


class AutomationAuditSeverity(str, Enum):
    """Severity rating for n8n workflow and GoHighLevel webhook audits."""

    PASS = "PASS"
    WARN = "WARN"
    CRITICAL = "CRITICAL"


@dataclass(frozen=True, slots=True)
class N8nWorkflowAuditReport:
    """Static security, reliability, and graph integrity audit report for an n8n workflow JSON."""

    workflow_name: str
    node_count: int
    hardcoded_secret_nodes: Tuple[str, ...]
    missing_retry_nodes: Tuple[str, ...]
    has_error_trigger: bool
    orphan_nodes: Tuple[str, ...]
    severity: AutomationAuditSeverity
    passed: bool
    findings: Tuple[str, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "workflow_name": self.workflow_name,
            "node_count": self.node_count,
            "hardcoded_secret_nodes": list(self.hardcoded_secret_nodes),
            "missing_retry_nodes": list(self.missing_retry_nodes),
            "has_error_trigger": self.has_error_trigger,
            "orphan_nodes": list(self.orphan_nodes),
            "severity": self.severity.value,
            "passed": self.passed,
            "findings": list(self.findings),
        }

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


@dataclass(frozen=True, slots=True)
class GhlWebhookAuditReport:
    """GoHighLevel lead/webhook attribution, dedup-key, and optional live delivery audit report."""

    total_payloads: int
    missing_attribution_indices: Tuple[int, ...]
    missing_dedup_key_indices: Tuple[int, ...]
    duplicate_dedup_keys: Tuple[str, ...]
    live_webhook_checked: bool
    live_webhook_delivered: Optional[bool]
    live_webhook_status: Optional[int]
    severity: AutomationAuditSeverity
    passed: bool
    findings: Tuple[str, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_payloads": self.total_payloads,
            "missing_attribution_indices": list(self.missing_attribution_indices),
            "missing_dedup_key_indices": list(self.missing_dedup_key_indices),
            "duplicate_dedup_keys": list(self.duplicate_dedup_keys),
            "live_webhook_checked": self.live_webhook_checked,
            "live_webhook_delivered": self.live_webhook_delivered,
            "live_webhook_status": self.live_webhook_status,
            "severity": self.severity.value,
            "passed": self.passed,
            "findings": list(self.findings),
        }

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


class ArchitectStrategy(str, Enum):
    USE_EXISTING = "USE_EXISTING"
    BUILD_NEW_TOOL = "BUILD_NEW_TOOL"
    HITL_REQUIRED = "HITL_REQUIRED"


@dataclass(frozen=True, slots=True)
class ArchitectDirective:
    """Structured Use-vs-Build directive returned by MultiExpertCouncil.consult_senior_architect."""

    strategy: ArchitectStrategy
    safety_rule: str
    action_steps: Tuple[str, ...]
    proof_command: str
    thread_url: str = ""
    rounds_used: int = 1
    raw_summary: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "strategy": self.strategy.value,
            "safety_rule": self.safety_rule,
            "action_steps": list(self.action_steps),
            "proof_command": self.proof_command,
            "thread_url": self.thread_url,
            "rounds_used": self.rounds_used,
            "raw_summary": self.raw_summary,
        }

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()

