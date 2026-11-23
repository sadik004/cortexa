# File: E:\Cortexa\src\cortexa\contracts\config.py
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional


def default_data_dir() -> Path:
    """Resolve mutable runtime data directory from env override or repo-relative root."""
    env_dir = os.environ.get("CORTEXA_DATA_DIR")
    if env_dir:
        return Path(env_dir)
    return Path(__file__).resolve().parents[3] / "data"


def _default_kb_dsn() -> str:
    return os.environ.get("CORTEXA_KB_DSN", f"sqlite:///{(default_data_dir() / 'cortexa_kb.db').as_posix()}")


def _default_pg_dsn() -> str:
    return os.environ.get("CORTEXA_POSTGRES_DSN", f"sqlite:///{(default_data_dir() / 'cortexa_records.db').as_posix()}")


@dataclass
class AuthConfig:
    api_key: Optional[str] = None
    bearer_token: Optional[str] = None
    headers: Dict[str, str] = field(default_factory=dict)

    def resolve(self, env: Optional[Dict[str, str]] = None) -> "AuthConfig":
        source = env if env is not None else os.environ
        resolved_key = (
            self.api_key
            or source.get("CORTEXA_API_KEY")
            or source.get("VEIL_API_KEY")
            or source.get("BP_API_KEY")
        )
        resolved_token = (
            self.bearer_token
            or source.get("CORTEXA_BEARER_TOKEN")
            or source.get("VEIL_BEARER_TOKEN")
            or source.get("BP_BEARER_TOKEN")
        )
        self.api_key = resolved_key
        self.bearer_token = resolved_token
        return self

    def to_auth_headers(self) -> Dict[str, str]:
        out = dict(self.headers)
        if self.api_key:
            out["X-API-Key"] = str(self.api_key)
        if self.bearer_token:
            out["Authorization"] = f"Bearer {self.bearer_token}"
        return out


@dataclass
class BrowserConfig:
    headless: bool = True
    browser_type: str = "chromium"
    profile_id: str = "win11_nvidia_rtx4070"
    timeout_ms: int = 30000
    viewport_width: int = 1920
    viewport_height: int = 1080
    locale: str = "en-US"
    max_memory_rss_mb: float = 512.0


@dataclass
class RetryConfig:
    max_attempts: int = 3
    base_delay: float = 0.05
    max_delay: float = 2.0
    exponential_backoff: bool = True
    jitter: bool = True


@dataclass
class CircuitBreakerConfig:
    failure_threshold: int = 3
    recovery_timeout: float = 5.0
    half_open_max_calls: int = 1


@dataclass
class ResolverConfig:
    confidence_threshold: float = 0.60
    enable_fuzzy: bool = True
    enable_semantic: bool = True
    enable_giou_visual: bool = True


@dataclass
class StorageConfig:
    kb_dsn: str = field(default_factory=_default_kb_dsn)
    postgres_dsn: str = field(default_factory=_default_pg_dsn)
    redis_url: str = field(default_factory=lambda: os.environ.get("CORTEXA_REDIS_URL", "redis://127.0.0.1:6379/0"))
    rabbitmq_url: str = field(default_factory=lambda: os.environ.get("CORTEXA_RABBITMQ_URL", "amqp://guest:guest@127.0.0.1:5672/"))


@dataclass
class CortexaConfig:
    browser: BrowserConfig = field(default_factory=BrowserConfig)
    retry: RetryConfig = field(default_factory=RetryConfig)
    circuit_breaker: CircuitBreakerConfig = field(default_factory=CircuitBreakerConfig)
    resolver: ResolverConfig = field(default_factory=ResolverConfig)
    storage: StorageConfig = field(default_factory=StorageConfig)
    auth: AuthConfig = field(default_factory=AuthConfig)
    headless: bool = True
    timeout_ms: int = 30000

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


AutomationConfig = CortexaConfig

