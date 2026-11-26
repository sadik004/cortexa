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

    def to_dict(self) -> Dict[str, Any]:
        return {
            "question": self.question,
            "domain": self.domain.value,
            "notebook_id": self.notebook_id,
            "opinions": [o.to_dict() for o in self.opinions],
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

