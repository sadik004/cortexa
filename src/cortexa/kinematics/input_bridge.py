"""Windows 1ms High-Resolution Timer, Honest Xvfb Probe & Trusted CDP Input Dispatcher."""
from __future__ import annotations

import ctypes
import logging
import shutil
import sys
from typing import Any, Dict, List, Sequence

_logger = logging.getLogger(__name__)


class WindowsHighResolutionTimer:
    """Context manager for 1ms multimedia timer scheduling (safe cross-platform execution)."""

    def __init__(self, period_ms: int = 1) -> None:
        if period_ms < 1 or period_ms > 50:
            raise ValueError("period_ms must be between 1 and 50 ms")
        self.period_ms = int(period_ms)
        self.resolution_ms = self.period_ms
        self.active = False

    def __enter__(self) -> "WindowsHighResolutionTimer":
        self.active = True
        if sys.platform == "win32" and hasattr(ctypes, "windll") and hasattr(ctypes.windll, "winmm"):
            try:
                ctypes.windll.winmm.timeBeginPeriod(self.period_ms)
            except (AttributeError, OSError) as exc:
                _logger.debug("winmm timeBeginPeriod unavailable: %s", exc)
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if self.active and sys.platform == "win32" and hasattr(ctypes, "windll") and hasattr(ctypes.windll, "winmm"):
            try:
                ctypes.windll.winmm.timeEndPeriod(self.period_ms)
            except (AttributeError, OSError) as exc:
                _logger.debug("winmm timeEndPeriod unavailable: %s", exc)
        self.active = False


class CDPAndOSInputBridge:
    """Translates biomechanical mouse and keystroke streams into trusted CDP Input domain commands."""

    EVENT_MAP: Dict[str, str] = {
        "mousemove": "mouseMoved",
        "mousedown": "mousePressed",
        "mouseup": "mouseReleased",
    }

    def __init__(self, display: str = ":99") -> None:
        self.display = str(display)
        self.mode = "CDP_USER_SPACE"

    def probe_virtual_display(self) -> Dict[str, Any]:
        """Probes system for virtual framebuffer (Xvfb) availability honestly without spoofed hardware."""
        xvfb_bin = shutil.which("Xvfb")
        return {
            "display": self.display,
            "xvfb_binary_detected": bool(xvfb_bin),
            "execution_mode": "LIVE_OS" if xvfb_bin else "CDP_HEADLESS_SAFE",
            "platform": sys.platform,
        }

    def compile_cdp_mouse_batch(
        self,
        pre_click_events: Sequence[Dict[str, Any]],
        button: str = "left",
    ) -> List[Dict[str, Any]]:
        """Converts raw pre-click trajectory events into native CDP Input.dispatchMouseEvent calls."""
        commands: List[Dict[str, Any]] = []
        event_map = self.EVENT_MAP
        for ev in pre_click_events:
            ev_type = str(ev.get("type", ""))
            if ev_type not in event_map:
                continue
            cdp_type = event_map[ev_type]
            commands.append({
                "method": "Input.dispatchMouseEvent",
                "params": {
                    "type": cdp_type,
                    "x": round(float(ev.get("x", 0.0)), 3),
                    "y": round(float(ev.get("y", 0.0)), 3),
                    "button": button if cdp_type != "mouseMoved" else "none",
                    "clickCount": 1 if cdp_type in ("mousePressed", "mouseReleased") else 0,
                },
                "t_ms": float(ev.get("t_ms", 0.0)),
                "is_trusted_cdp": True,
            })
        return commands

