# File: E:\Cortexa\src\cortexa\contracts\models.py
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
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

