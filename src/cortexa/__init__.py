"""Cortexa root package."""
from __future__ import annotations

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
from cortexa.cortexa_facade import (
    BP,
    Cortexa,
    PowerPlayOrchestrator,
    ScrapeOptions,
    ScrapeResult,
    Veil,
)

__version__ = "1.0.0"

__all__ = [
    "Cortexa",
    "BP",
    "Veil",
    "ScrapeOptions",
    "ScrapeResult",
    "PowerPlayOrchestrator",
    "__version__",
    "AuthConfig",
    "AutomationConfig",
    "BrowserConfig",
    "CircuitBreakerConfig",
    "CortexaConfig",
    "ResolverConfig",
    "RetryConfig",
    "StorageConfig",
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
