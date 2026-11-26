"""Session management, browser context pooling, and DOM inspection subsystem."""
from __future__ import annotations

from cortexa.session.chrome_cdp_hub import (
    DEFAULT_CDP_PREFERRED_PORT,
    CDPHubEndpoint,
    SharedChromeCDPHub,
    discover_running_hub,
    find_free_cdp_port,
    probe_cdp_version,
)
from cortexa.session.hybrid_auth_manager import (
    REDACTED_PLACEHOLDER,
    DotEnvCredentialVault,
    HybridAuthSessionManager,
    detect_auth_challenge,
    verify_dotenv_gitignored,
)
from cortexa.session.live_mcp_session import LiveMCPSessionManager, LiveSession

__all__ = [
    "CDPHubEndpoint",
    "DEFAULT_CDP_PREFERRED_PORT",
    "DotEnvCredentialVault",
    "HybridAuthSessionManager",
    "LiveMCPSessionManager",
    "LiveSession",
    "REDACTED_PLACEHOLDER",
    "SharedChromeCDPHub",
    "detect_auth_challenge",
    "discover_running_hub",
    "find_free_cdp_port",
    "probe_cdp_version",
    "verify_dotenv_gitignored",
]
