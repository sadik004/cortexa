# File: E:\Cortexa\src\cortexa\contracts\exceptions.py
from __future__ import annotations

from collections import OrderedDict
from enum import Enum
from typing import Optional


class CortexaError(Exception):
    """Base exception for all Cortexa engine errors."""


BehavioralPlaywrightError = CortexaError
VeilError = CortexaError


class ConfigurationError(CortexaError):
    """Invalid or contradictory configuration parameter."""


class BrowserProviderError(CortexaError):
    """Browser provider launch or session failure."""


class ProviderUnavailableError(BrowserProviderError, RuntimeError):
    """Requested optional provider is not installed or unavailable."""

    def __init__(self, display_name: str = "provider", module: str = "", install_hint: str = "") -> None:
        self.display_name = display_name
        self.module = module or display_name
        self.install_hint = install_hint or f"pip install {self.module}"
        msg = f"Provider '{self.display_name}' (module '{self.module}') is unavailable. Install via: {self.install_hint}"
        super().__init__(msg)


class NavigationError(CortexaError):
    """Navigation or page load failure."""


class ElementResolutionError(CortexaError):
    """Failed to resolve selector across all tiers."""


class ExtractionError(CortexaError):
    """DOM or schema extraction failure."""


class CircuitBreakerError(CortexaError):
    """Circuit breaker is open."""


class TimeoutError(CortexaError):
    """Operation exceeded timeout budget."""


class PoisonedPayloadError(CortexaError):
    """Target returned shadow-banned, honeypot, or prompt-injected payload."""


class OperationType(str, Enum):
    READ_ONLY = "read_only"
    READ = "read_only"
    IDEMPOTENT_WRITE = "idempotent_write"
    WRITE = "idempotent_write"
    NON_IDEMPOTENT = "non_idempotent"


class IdempotencyGuard:
    """Prevents duplicate execution of non-idempotent mutations during retry cascades (RFC 9110 §9.2.2)."""

    def __init__(self, max_keys: int = 10_000) -> None:
        self._max_keys: int = max(1, int(max_keys))
        self._seen_keys: OrderedDict[str, None] = OrderedDict()

    def check_and_record(self, key: str) -> bool:
        norm_key = str(key or "").strip()
        if not norm_key:
            raise ValueError("Idempotency key cannot be empty")
        if norm_key in self._seen_keys:
            self._seen_keys.move_to_end(norm_key)
            return False
        self._seen_keys[norm_key] = None
        if len(self._seen_keys) > self._max_keys:
            self._seen_keys.popitem(last=False)
        return True

    def can_retry(
        self,
        op_type: OperationType,
        attempt: int,
        explicit_idempotent: Optional[bool] = None,
    ) -> bool:
        if attempt <= 0:
            return True
        if explicit_idempotent is not None:
            return bool(explicit_idempotent)
        return op_type in (OperationType.READ_ONLY, OperationType.IDEMPOTENT_WRITE)

