"""Cortexa contracts, data models, configuration, exceptions, and architectural gates."""
from __future__ import annotations

from cortexa.contracts.arch_gate import (
    ArchitectureAndAntiGamingGate,
    AuditReport,
    ViolationRecord,
)
from cortexa.contracts.config import (
    AuthConfig,
    AutomationConfig,
    BrowserConfig,
    CircuitBreakerConfig,
    CortexaConfig,
    ResolverConfig,
    RetryConfig,
    StorageConfig,
)
from cortexa.contracts.exceptions import (
    BehavioralPlaywrightError,
    BrowserProviderError,
    CircuitBreakerError,
    ConfigurationError,
    CortexaError,
    ElementResolutionError,
    ExtractionError,
    IdempotencyGuard,
    NavigationError,
    OperationType,
    PoisonedPayloadError,
    ProviderUnavailableError,
    TimeoutError,
    VeilError,
)
from cortexa.contracts.models import (
    ApiResponse,
    BoundingBox,
    DOMElement,
    DomainBypassRecipeDTO,
    ExtractionRecord,
    ResolutionResult,
    ResolutionStrategy,
    SitePlaybookDTO,
    TransportTier,
)
from cortexa.contracts.sanitized_logger import (
    SanitizedLogFormatter,
    UnifiedProtocolSecurityAuditor,
)
from cortexa.contracts.mutation_testing_engine import (
    AdversarialMutationTestingBattery,
    MutationTrialReport,
)

__all__ = [
    # Arch Gate
    "AdversarialMutationTestingBattery",
    "ArchitectureAndAntiGamingGate",
    "AuditReport",
    "MutationTrialReport",
    "SanitizedLogFormatter",
    "UnifiedProtocolSecurityAuditor",
    "ViolationRecord",
    # Models
    "ApiResponse",
    "BoundingBox",
    "DOMElement",
    "DomainBypassRecipeDTO",
    "ExtractionRecord",
    "ResolutionResult",
    "ResolutionStrategy",
    "SitePlaybookDTO",
    "TransportTier",
    # Config
    "AuthConfig",
    "AutomationConfig",
    "BrowserConfig",
    "CircuitBreakerConfig",
    "CortexaConfig",
    "ResolverConfig",
    "RetryConfig",
    "StorageConfig",
    # Exceptions & Resilience
    "CortexaError",
    "BehavioralPlaywrightError",
    "VeilError",
    "ConfigurationError",
    "BrowserProviderError",
    "ProviderUnavailableError",
    "NavigationError",
    "ElementResolutionError",
    "ExtractionError",
    "CircuitBreakerError",
    "TimeoutError",
    "PoisonedPayloadError",
    "OperationType",
    "IdempotencyGuard",
]
