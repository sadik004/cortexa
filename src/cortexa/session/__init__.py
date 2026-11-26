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
from cortexa.session.live_mcp_session import LiveMCPSessionManager, LiveSession

__all__ = [
    "CDPHubEndpoint",
    "DEFAULT_CDP_PREFERRED_PORT",
    "LiveMCPSessionManager",
    "LiveSession",
    "SharedChromeCDPHub",
    "discover_running_hub",
    "find_free_cdp_port",
    "probe_cdp_version",
]
