"""Live Interactive Chrome & Playwright Session Manager for Cortexa MCP Server."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
import os
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse
import urllib.request

from cortexa.contracts.exceptions import CortexaError, ProviderUnavailableError
from cortexa.distill.fit_markdown import FitMarkdownDistiller
from cortexa.kinematics.keystroke_dynamics import WeibullKeystrokeEngine
from cortexa.kinematics.neuromuscular_tremor import CostelloSaccadicBezierEngine
from cortexa.stealth.canvas_noise_spoofer import Mulberry32CanvasSpoofer
from cortexa.stealth.coherent_profiles import CoherentProfileLoader
from cortexa.stealth.navigator_mask import NavigatorPropertyMask
from cortexa.stealth.v8_stack_shield import V8BytecodeAndStackShield
from cortexa.stealth.webgl_shader_spoofer import WebGLVendorRendererSpoofer

logger = logging.getLogger(__name__)

try:
    from playwright.async_api import async_playwright
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False
    async_playwright = None  # type: ignore[assignment]

_SESSION_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_CDP_ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_SENSITIVE_KEYWORDS = (
    "delete", "remove", "pay", "purchase", "checkout",
    "transfer", "submit order", "change password", "destroy", "wipe",
)

_DOM_SNAPSHOT_JS = """
() => {
    const q = 'a, button, input, textarea, select, details, summary, [role], [onclick], [tabindex="0"], [contenteditable="true"], [contenteditable=""]';
    const elements = [];
    let index = 1;
    for (const el of document.querySelectorAll(q)) {
        const rect = el.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) continue;
        const style = window.getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') continue;
        const tag = el.tagName.toLowerCase();
        const role = (el.getAttribute('role') || '').toLowerCase();
        let text = (el.innerText || el.textContent || el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.getAttribute('value') || el.getAttribute('title') || '').trim();
        text = text.replace(/\\s+/g, ' ').slice(0, 80);
        let selector = tag;
        if (el.id) selector = '#' + CSS.escape(el.id);
        else if (el.name) selector = tag + '[name="' + CSS.escape(el.name) + '"]';
        else if (el.getAttribute('data-testid')) selector = '[data-testid="' + CSS.escape(el.getAttribute('data-testid')) + '"]';
        else if (el.getAttribute('aria-label')) selector = tag + '[aria-label="' + CSS.escape(el.getAttribute('aria-label')) + '"]';
        else if (el.className && typeof el.className === 'string') {
            const c = el.className.trim().split(/\\s+/)[0];
            if (c && !c.includes(':') && !c.includes('[')) selector += '.' + CSS.escape(c);
        }
        elements.push({
            ref_id: index++, tag, role: role || tag, text,
            type: el.getAttribute('type') || '', name: el.getAttribute('name') || '', selector,
            center_x: Math.round(rect.left + rect.width / 2),
            center_y: Math.round(rect.top + rect.height / 2),
            bbox: { x: Math.round(rect.left), y: Math.round(rect.top), width: Math.round(rect.width), height: Math.round(rect.height) }
        });
        if (index > 100) break;
    }
    return elements;
}
"""

_HIT_TEST_POINT_JS = """
([x, y]) => {
    const el = document.elementFromPoint(x, y);
    if (!el) return null;
    const tag = el.tagName.toLowerCase();
    const text = (el.innerText || el.textContent || el.getAttribute('aria-label') || el.getAttribute('value') || '').trim();
    const id = el.id ? ('#' + el.id) : '';
    const name = el.getAttribute('name') || '';
    return { tag, text: text.slice(0, 120), selector: id || (name ? tag + '[name="' + name + '"]' : tag) };
}
"""


def _launch_desktop_chrome_cdp(cdp_port: int = 9222) -> bool:
    """Launch Chrome into interactive desktop (WinSta0\\Default) so user can see it."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    candidates = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("LocalAppData", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
    ]
    chrome_exe = next((p for p in candidates if p.exists()), None)
    if not chrome_exe:
        return False

    class STARTUPINFO(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
            ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
            ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
            ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
            ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD), ("lpReserved2", ctypes.c_void_p),
            ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE),
        ]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
            ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD),
        ]

    si = STARTUPINFO()
    si.cb = ctypes.sizeof(STARTUPINFO)
    si.lpDesktop = "WinSta0\\Default"
    pi = PROCESS_INFORMATION()
    profile = Path.home() / ".cortexa" / "chrome_profile"
    cmd = f'"{chrome_exe}" --remote-debugging-port={cdp_port} --user-data-dir="{profile}" https://www.google.com'
    res = ctypes.windll.kernel32.CreateProcessW(None, cmd, None, None, False, 0, None, None, ctypes.byref(si), ctypes.byref(pi))
    if res and pi.hProcess:
        ctypes.windll.kernel32.CloseHandle(pi.hProcess)
        ctypes.windll.kernel32.CloseHandle(pi.hThread)
        return True
    return False


def _validate_session_id(session_id: Optional[str]) -> str:
    if session_id is None:
        return "default"
    clean = str(session_id).strip()
    if not _SESSION_ID_RE.match(clean):
        raise ValueError(f"Invalid session_id '{session_id}'. Must match ^[a-zA-Z0-9_-]{{1,64}}$.")
    return clean


def _validate_cdp_url(cdp_url: str) -> str:
    parsed = urlparse(str(cdp_url).strip())
    if (parsed.scheme or "").lower() not in {"http", "https"} or (parsed.hostname or "").lower() not in _CDP_ALLOWED_HOSTS:
        raise CortexaError(f"Rejected unsafe cdp_url '{cdp_url}'. Only localhost/127.0.0.1 HTTP(S) CDP endpoints are allowed.")
    return str(cdp_url).strip()


def _validate_navigation_url(url: str, blocked_domains: Sequence[str], allow_non_http: bool = False) -> None:
    parsed = urlparse(str(url).strip())
    scheme = (parsed.scheme or "").lower()
    if not allow_non_http and scheme not in {"http", "https"}:
        raise CortexaError(f"Navigation to non-HTTP(S) scheme '{scheme or '<empty>'}' rejected by security policy.")
    host = (parsed.hostname or "").lower()
    for raw_blocked in blocked_domains:
        blocked = str(raw_blocked).strip().lower().lstrip(".")
        if blocked and (host == blocked or host.endswith("." + blocked)):
            raise CortexaError(f"Navigation to blocked domain '{host}' denied by security policy.")


def _validate_user_data_dir(user_data_dir: str, allowed_root: Optional[Path] = None) -> Path:
    raw = Path(user_data_dir)
    if ".." in raw.parts:
        raise CortexaError(f"Invalid user_data_dir '{user_data_dir}': path traversal ('..') is forbidden.")
    resolved = (allowed_root / raw).resolve() if (allowed_root is not None and not raw.is_absolute()) else raw.resolve()
    if len(resolved.parts) <= 1:
        raise CortexaError(f"Invalid user_data_dir '{user_data_dir}': filesystem root cannot be used as profile.")
    if allowed_root is not None and not resolved.is_relative_to(allowed_root):
        raise CortexaError(f"user_data_dir '{user_data_dir}' escapes isolated tenant root '{allowed_root}'.")
    return resolved


@dataclass
class LiveSession:
    """State for an open interactive browser session."""

    session_id: str
    context: Any
    page: Any
    browser: Optional[Any] = None
    mode: str = "persistent"
    profile_key: str = ""
    profile_id: str = "WIN11_CHROME124_NVIDIA"
    created_at: float = field(default_factory=time.time)
    last_active: float = field(default_factory=time.time)
    mouse_pos: Tuple[float, float] = (0.0, 0.0)
    indexed_elements: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    blocked_domains: List[str] = field(default_factory=list)

    async def close(self, close_context: bool = True) -> None:
        """Safely close tab (and optionally persistent context) without harming external CDP browsers."""
        try:
            if hasattr(self.page, "is_closed") and not self.page.is_closed():
                await self.page.close()
        except Exception as exc:
            logger.debug("Error closing page %s: %s", self.session_id, exc)
        if self.mode == "cdp" or not close_context:
            return
        try:
            if self.context is not None:
                await self.context.close()
        except Exception as exc:
            logger.debug("Error closing context %s: %s", self.session_id, exc)
        if self.browser is not None:
            try:
                await self.browser.close()
            except Exception as exc:
                logger.debug("Error closing browser %s: %s", self.session_id, exc)


class LiveMCPSessionManager:
    """Thread-safe manager for interactive Chrome and Playwright browser sessions."""

    def __init__(
        self,
        default_cdp_url: str = "http://127.0.0.1:9222",
        default_user_data_dir: Optional[str] = None,
        default_headless: bool = False,
        allowed_screenshot_dir: Optional[str] = None,
        allowed_profile_root: Optional[str] = None,
        allow_cdp: bool = True,
    ) -> None:
        self.default_cdp_url = default_cdp_url if allow_cdp else ""
        self.default_user_data_dir = default_user_data_dir or str(Path.home() / ".cortexa" / "chrome_profile")
        self.default_headless = default_headless
        self.screenshot_dir = Path(allowed_screenshot_dir or (Path.home() / ".cortexa" / "screenshots")).resolve()
        self.allowed_profile_root = Path(allowed_profile_root).resolve() if allowed_profile_root else None
        self.allow_cdp = allow_cdp
        self._open_lock: Optional[asyncio.Lock] = None
        self._sessions: Dict[str, LiveSession] = {}
        self._persistent_contexts: Dict[str, Any] = {}
        self._lock = threading.Lock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._pw: Optional[Any] = None
        self.distiller = FitMarkdownDistiller()

    def _ensure_loop(self) -> asyncio.AbstractEventLoop:
        with self._lock:
            if self._loop is None or self._loop.is_closed():
                ready_event = threading.Event()

                def _loop_thread_worker() -> None:
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    self._loop = loop
                    ready_event.set()
                    loop.run_forever()

                th = threading.Thread(target=_loop_thread_worker, daemon=True, name="CortexaLiveMCPLoopThread")
                th.start()
                self._thread = th
                ready_event.wait(timeout=10.0)
            if self._loop is None or self._loop.is_closed():
                raise RuntimeError("Live MCP background event loop failed to start")
            return self._loop

    def _run_coro(self, coro: Any, timeout: float = 60.0) -> Any:
        return asyncio.run_coroutine_threadsafe(coro, self._ensure_loop()).result(timeout=timeout)

    def _build_stealth_init_script(self, profile_id: str, *, canvas_seed: Optional[int] = None) -> str:
        prof = CoherentProfileLoader.get_profile(profile_id)
        eff_seed = canvas_seed if canvas_seed is not None else int.from_bytes(os.urandom(4), "big")
        return "\n".join([
            V8BytecodeAndStackShield.build_init_script(),
            NavigatorPropertyMask.build_init_script(prof),
            WebGLVendorRendererSpoofer.build_init_script(prof),
            Mulberry32CanvasSpoofer.build_init_script(eff_seed),
        ])

    def _probe_cdp(self, cdp_url: str) -> bool:
        """Probe whether localhost Chrome DevTools Protocol endpoint is responding."""
        clean_url = f"{_validate_cdp_url(cdp_url).rstrip('/')}/json/version"
        try:
            req = urllib.request.Request(clean_url, headers={"User-Agent": "CortexaProbe"})
            with urllib.request.urlopen(req, timeout=0.6) as resp:
                return resp.status == 200
        except Exception as exc:
            logger.debug("CDP probe at %s failed: %s", clean_url, exc)
            return False

    async def _async_ensure_playwright(self) -> Any:
        if not PLAYWRIGHT_AVAILABLE or async_playwright is None:
            raise ProviderUnavailableError("playwright", "playwright", "pip install playwright && playwright install chromium")
        if self._pw is None:
            self._pw = await async_playwright().start()
        return self._pw

    async def _async_open_session(
        self,
        url: str,
        session_id: Optional[str] = None,
        cdp_url: Optional[str] = None,
        user_data_dir: Optional[str] = None,
        headless: Optional[bool] = None,
        profile_id: str = "WIN11_CHROME124_NVIDIA",
        blocked_domains: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        sid = _validate_session_id(session_id)
        eff_blocked = list(blocked_domains or [])
        if url:
            _validate_navigation_url(url, eff_blocked)

        if cdp_url is not None and not self.allow_cdp:
            raise CortexaError("CDP connection is disabled for this tenant session.")

        if self._open_lock is None:
            self._open_lock = asyncio.Lock()

        async with self._open_lock:
            with self._lock:
                existing = self._sessions.get(sid)
            if existing is not None:
                existing.last_active = time.time()
                if blocked_domains is not None:
                    existing.blocked_domains = eff_blocked
                _validate_navigation_url(url, existing.blocked_domains)
                if hasattr(existing.page, "is_closed") and existing.page.is_closed():
                    existing.page = await existing.context.new_page()
                if url and url != "https://localhost":
                    await existing.page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    _validate_navigation_url(existing.page.url, existing.blocked_domains)
                return {
                    "session_id": sid, "mode": existing.mode, "reused": True,
                    "url": existing.page.url, "title": await existing.page.title(), "profile_id": existing.profile_id,
                }

            effective_headless = headless if headless is not None else self.default_headless
            target_cdp = cdp_url if cdp_url is not None else self.default_cdp_url
            is_cdp_live = False
            if self.allow_cdp:
                # Auto-discover running SharedChromeCDPHub for the requested profile first (zero ProcessSingleton lock)
                if cdp_url is None:
                    from cortexa.session.chrome_cdp_hub import discover_running_hub

                    candidate_profile = _validate_user_data_dir(
                        user_data_dir or self.default_user_data_dir,
                        allowed_root=self.allowed_profile_root,
                    )
                    hub_ep = await asyncio.to_thread(discover_running_hub, candidate_profile)
                    if hub_ep is not None:
                        target_cdp = hub_ep.cdp_url
                        is_cdp_live = True

                if not is_cdp_live and target_cdp:
                    _validate_cdp_url(target_cdp)
                    is_cdp_live = await asyncio.to_thread(self._probe_cdp, target_cdp)
                    if not is_cdp_live and not effective_headless and sys.platform == "win32":
                        from cortexa.session.chrome_cdp_hub import SharedChromeCDPHub

                        candidate_profile = _validate_user_data_dir(
                            user_data_dir or self.default_user_data_dir,
                            allowed_root=self.allowed_profile_root,
                        )
                        parsed_cdp = urlparse(target_cdp)
                        hub = SharedChromeCDPHub(
                            candidate_profile,
                            preferred_port=int(parsed_cdp.port or 9224),
                            headless=False,
                        )
                        try:
                            hub_ep = await asyncio.to_thread(hub.ensure_running)
                            target_cdp = hub_ep.cdp_url
                            is_cdp_live = True
                        except Exception as hub_exc:
                            logger.warning("SharedChromeCDPHub desktop launch failed: %s", hub_exc)

            pw = await self._async_ensure_playwright()
            browser_obj: Optional[Any] = None
            context_obj: Any = None
            page_obj: Any = None
            mode = "persistent"
            profile_key = ""

            if is_cdp_live and target_cdp:
                try:
                    browser_obj = await pw.chromium.connect_over_cdp(target_cdp)
                    contexts = browser_obj.contexts
                    context_obj = contexts[0] if contexts else await browser_obj.new_context()
                    page_obj = await context_obj.new_page()
                    await page_obj.add_init_script(self._build_stealth_init_script(profile_id))
                    mode = "cdp"
                except Exception as exc:
                    logger.warning("CDP connect failed (%s), falling back to persistent profile: %s", target_cdp, exc)
                    is_cdp_live = False

            if not is_cdp_live:
                profile_dir = _validate_user_data_dir(user_data_dir or self.default_user_data_dir, allowed_root=self.allowed_profile_root)
                profile_dir.mkdir(parents=True, exist_ok=True)
                profile_key = str(profile_dir)
                with self._lock:
                    cached_ctx = self._persistent_contexts.get(profile_key)
                if cached_ctx is not None:
                    try:
                        page_obj = await cached_ctx.new_page()
                        context_obj = cached_ctx
                    except Exception as exc:
                        logger.info("Cached persistent context for %s invalid (%s); relaunching", profile_key, exc)
                        with self._lock:
                            self._persistent_contexts.pop(profile_key, None)
                        cached_ctx = None
                if cached_ctx is None:
                    launch_args = ["--disable-blink-features=AutomationControlled", "--disable-infobars", "--no-default-browser-check", "--no-first-run"]
                    try:
                        context_obj = await pw.chromium.launch_persistent_context(
                            profile_key, channel="chrome", headless=effective_headless, args=launch_args, viewport={"width": 1280, "height": 800},
                        )
                    except Exception as chrome_exc:
                        logger.info("System Chrome channel launch failed (%s); launching bundled Chromium", chrome_exc)
                        context_obj = await pw.chromium.launch_persistent_context(
                            profile_key, headless=effective_headless, args=launch_args, viewport={"width": 1280, "height": 800},
                        )
                    await context_obj.add_init_script(self._build_stealth_init_script(profile_id))
                    with self._lock:
                        self._persistent_contexts[profile_key] = context_obj
                    pages = context_obj.pages
                    page_obj = pages[0] if pages else await context_obj.new_page()

            if url and url != "https://localhost":
                await page_obj.goto(url, wait_until="domcontentloaded", timeout=30000)
                _validate_navigation_url(page_obj.url, eff_blocked)

            session = LiveSession(
                session_id=sid, context=context_obj, page=page_obj, browser=browser_obj,
                mode=mode, profile_key=profile_key, profile_id=profile_id, blocked_domains=eff_blocked,
            )
            with self._lock:
                self._sessions[sid] = session
            return {
                "session_id": sid, "mode": mode, "reused": False,
                "url": page_obj.url, "title": await page_obj.title(), "profile_id": profile_id,
            }

    def _get_session_or_raise(self, session_id: str) -> LiveSession:
        sid = _validate_session_id(session_id)
        with self._lock:
            session = self._sessions.get(sid)
        if session is None:
            raise KeyError(f"Active session '{sid}' not found. Call stealth_open_page first.")
        return session

    async def _async_get_snapshot(
        self,
        session_id: str,
        max_markdown_chars: int = 6_000,
        include_elements: bool = False,
    ) -> Dict[str, Any]:
        session = self._get_session_or_raise(session_id)
        session.last_active = time.time()
        page = session.page
        elements: List[Dict[str, Any]] = await page.evaluate(_DOM_SNAPSHOT_JS)
        session.indexed_elements = {int(el["ref_id"]): el for el in elements}
        summary_lines = []
        for el in elements:
            if el.get("ref_id") is not None:
                summary_lines.append(
                    f'[{el["ref_id"]}] <{el["tag"]}> "{el["text"]}" (x={el["center_x"]}, y={el["center_y"]})'
                )
            else:
                summary_lines.append(
                    f'<{el["tag"]}> "{el["text"]}" (selector="{el["selector"]}", x={el["center_x"]}, y={el["center_y"]})'
                )
        distilled = self.distiller.distill(await page.content())
        full_md = distilled.fit_markdown or distilled.raw_markdown or ""
        total_md_chars = len(full_md)
        if max_markdown_chars > 0 and total_md_chars > max_markdown_chars:
            capped_md = full_md[:max_markdown_chars]
            md_truncated = True
        else:
            capped_md = full_md
            md_truncated = False
        payload: Dict[str, Any] = {
            "session_id": session.session_id,
            "url": page.url,
            "title": await page.title(),
            "element_count": len(elements),
            "indexed_summary": "\n".join(summary_lines),
            "markdown": capped_md,
            "markdown_truncated": md_truncated,
            "markdown_total_chars": total_md_chars,
        }
        if include_elements:
            payload["elements"] = elements
        return payload

    async def _async_navigate(self, session_id: str, url: str) -> Dict[str, Any]:
        session = self._get_session_or_raise(session_id)
        session.last_active = time.time()
        _validate_navigation_url(url, session.blocked_domains)
        await session.page.goto(url, wait_until="domcontentloaded", timeout=30000)
        _validate_navigation_url(session.page.url, session.blocked_domains)
        return {"session_id": session.session_id, "status": "NAVIGATED", "url": session.page.url, "title": await session.page.title()}

    async def _async_click(
        self, session_id: str, ref_id: Optional[int] = None, selector: Optional[str] = None,
        x: Optional[float] = None, y: Optional[float] = None, confirm_sensitive: bool = False, dry_run: bool = False,
    ) -> Dict[str, Any]:
        session = self._get_session_or_raise(session_id)
        session.last_active = time.time()
        page = session.page
        target_desc, elem_text, elem_sel, target_x, target_y = "", "", "", 0.0, 0.0

        if ref_id is not None:
            elem = session.indexed_elements.get(int(ref_id))
            if not elem:
                raise ValueError(f"ref_id [{ref_id}] not found in latest snapshot of session '{session.session_id}'.")
            target_x, target_y = float(elem["center_x"]), float(elem["center_y"])
            elem_text, elem_sel = str(elem.get("text", "")), str(elem.get("selector", ""))
            target_desc = f'[{ref_id}] <{elem.get("tag")}> "{elem_text}"'
        elif selector is not None:
            loc = page.locator(selector).first
            box = await loc.bounding_box()
            if not box:
                raise ValueError(f"Selector '{selector}' not visible or not found on page.")
            target_x, target_y = float(box["x"] + box["width"] / 2), float(box["y"] + box["height"] / 2)
            elem_text, elem_sel = (await loc.inner_text()).strip(), selector
            target_desc = f'{selector} ("{elem_text}")'
        elif x is not None and y is not None:
            target_x, target_y = float(x), float(y)
            target_desc = f"coordinates ({x}, {y})"
            for el in session.indexed_elements.values():
                bbox = el.get("bbox") or {}
                bx, by, bw, bh = float(bbox.get("x", 0)), float(bbox.get("y", 0)), float(bbox.get("width", 0)), float(bbox.get("height", 0))
                if bx <= target_x <= (bx + bw) and by <= target_y <= (by + bh):
                    elem_text, elem_sel = str(el.get("text", "")), str(el.get("selector", ""))
                    target_desc = f'coordinates ({x}, {y}) -> "{elem_text}"'
                    break
            if not elem_text:
                hit = await page.evaluate(_HIT_TEST_POINT_JS, [target_x, target_y])
                if isinstance(hit, dict):
                    elem_text, elem_sel = str(hit.get("text", "")), str(hit.get("selector", ""))
                    if elem_text:
                        target_desc = f'coordinates ({x}, {y}) -> "{elem_text}"'
        else:
            raise ValueError("Must provide either ref_id, selector, or (x, y) coordinates for click.")

        combined = f"{elem_text} {elem_sel} {target_desc}".lower()
        if any(kw in combined for kw in _SENSITIVE_KEYWORDS) and not confirm_sensitive:
            return {
                "status": "WARNING_SENSITIVE_ACTION_REQUIRES_CONFIRMATION",
                "message": f"Target '{target_desc}' detected as potentially destructive/sensitive action. Pass confirm_sensitive=True to execute.",
                "target": target_desc, "x": target_x, "y": target_y,
            }
        if dry_run:
            return {"status": "DRY_RUN", "message": f"Dry-run passed for click on '{target_desc}'.", "target": target_desc, "x": target_x, "y": target_y}

        pts = CostelloSaccadicBezierEngine(seed=int(time.time() * 1000) % 100000).generate_saccadic_bezier(session.mouse_pos, (target_x, target_y), steps=12)
        for pt in pts:
            await page.mouse.move(pt.x, pt.y)
        await page.mouse.click(target_x, target_y)
        session.mouse_pos = (target_x, target_y)
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=2000)
        except Exception as exc:
            logger.debug("DOM settle wait timed out or skipped: %s", exc)
        return {"status": "CLICKED", "session_id": session.session_id, "target": target_desc, "x": target_x, "y": target_y, "url": page.url}

    async def _async_type_text(
        self, session_id: str, text: str, ref_id: Optional[int] = None, selector: Optional[str] = None,
        clear_first: bool = False, press_enter: bool = False, dry_run: bool = False,
        keystroke_seed: Optional[int] = None,
    ) -> Dict[str, Any]:
        session = self._get_session_or_raise(session_id)
        session.last_active = time.time()
        page = session.page
        if ref_id is not None and int(ref_id) not in session.indexed_elements:
            raise ValueError(f"ref_id [{ref_id}] not found in latest snapshot of session '{session.session_id}'.")
        if dry_run:
            return {"status": "DRY_RUN", "session_id": session.session_id, "text_length": len(text), "url": page.url}

        if ref_id is not None:
            elem = session.indexed_elements[int(ref_id)]
            await page.mouse.click(elem["center_x"], elem["center_y"])
            session.mouse_pos = (float(elem["center_x"]), float(elem["center_y"]))
        elif selector is not None:
            await page.click(selector)
        if clear_first:
            await page.keyboard.press("Control+A")
            await page.keyboard.press("Backspace")

        eff_seed = keystroke_seed if keystroke_seed is not None else int.from_bytes(os.urandom(4), "big")
        events = WeibullKeystrokeEngine(seed=eff_seed).generate_typing_sequence(text)
        keydown_ts = [float(ev["timestamp_ms"]) for ev in events if ev.get("event") == "keydown"]
        for idx, char in enumerate(text):
            delta_ms = max(5, min(60, int(round(keydown_ts[idx] - (keydown_ts[idx - 1] if idx > 0 else 0.0))))) if idx < len(keydown_ts) else 15
            if delta_ms > 0:
                await asyncio.sleep(delta_ms / 1000.0)
            await page.keyboard.type(char)
        if press_enter:
            await page.keyboard.press("Enter")
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=2000)
        except Exception as exc:
            logger.debug("DOM settle wait timed out or skipped: %s", exc)
        return {"status": "TYPED", "session_id": session.session_id, "text_length": len(text), "url": page.url}

    async def _async_screenshot(self, session_id: str, output_path: Optional[str] = None, full_page: bool = False) -> Dict[str, Any]:
        session = self._get_session_or_raise(session_id)
        session.last_active = time.time()
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        if output_path:
            raw_p = Path(output_path)
            out_p = (self.screenshot_dir / raw_p).resolve() if not raw_p.is_absolute() else raw_p.resolve()
            if not out_p.is_relative_to(self.screenshot_dir):
                raise CortexaError(f"Screenshot output_path '{output_path}' escapes allowed directory '{self.screenshot_dir}'.")
            if out_p.suffix.lower() != ".png":
                raise ValueError(f"Screenshot output_path must have '.png' extension, got '{out_p.suffix}'.")
            out_p.parent.mkdir(parents=True, exist_ok=True)
        else:
            out_p = (self.screenshot_dir / f"{session.session_id}_{int(time.time() * 1000)}.png").resolve()
        png_bytes = await session.page.screenshot(full_page=full_page)
        out_p.write_bytes(png_bytes)
        return {"status": "CAPTURED", "session_id": session.session_id, "path": str(out_p), "bytes_len": len(png_bytes), "url": session.page.url}

    async def _async_close_session(self, session_id: Optional[str] = None) -> Dict[str, Any]:
        if session_id is None:
            with self._lock:
                items = list(self._sessions.items())
                self._sessions.clear()
                self._persistent_contexts.clear()
            for _, s in items:
                await s.close(close_context=True)
            return {"status": "ALL_CLOSED", "closed_count": len(items)}
        sid = _validate_session_id(session_id)
        with self._lock:
            s = self._sessions.pop(sid, None)
            should_close_ctx = False
            if s is not None and s.mode == "persistent":
                if not any(o.mode == "persistent" and o.profile_key == s.profile_key for o in self._sessions.values()):
                    should_close_ctx = True
                    self._persistent_contexts.pop(s.profile_key, None)
        if s is not None:
            await s.close(close_context=should_close_ctx)
            return {"status": "CLOSED", "session_id": sid}
        return {"status": "NOT_FOUND", "session_id": sid}

    async def _async_list_sessions(self) -> List[Dict[str, Any]]:
        with self._lock:
            items = list(self._sessions.items())
        results: List[Dict[str, Any]] = []
        for sid, s in items:
            try:
                results.append({
                    "session_id": sid, "mode": s.mode, "url": s.page.url, "title": await s.page.title(),
                    "element_count": len(s.indexed_elements), "created_at": s.created_at, "last_active": s.last_active,
                })
            except Exception as exc:
                logger.debug("Failed querying session %s metadata: %s", sid, exc)
        return results

    def has_session(self, session_id: str) -> bool:
        try:
            sid = _validate_session_id(session_id)
        except ValueError:
            return False
        with self._lock:
            return sid in self._sessions

    def open_session(self, url: str, session_id: Optional[str] = None, cdp_url: Optional[str] = None, user_data_dir: Optional[str] = None, headless: Optional[bool] = None, profile_id: str = "WIN11_CHROME124_NVIDIA", blocked_domains: Optional[List[str]] = None) -> Dict[str, Any]:
        return self._run_coro(self._async_open_session(url=url, session_id=session_id, cdp_url=cdp_url, user_data_dir=user_data_dir, headless=headless, profile_id=profile_id, blocked_domains=blocked_domains))

    def get_snapshot(
        self,
        session_id: str,
        max_markdown_chars: int = 6_000,
        include_elements: bool = False,
    ) -> Dict[str, Any]:
        return self._run_coro(
            self._async_get_snapshot(
                session_id,
                max_markdown_chars=max_markdown_chars,
                include_elements=include_elements,
            )
        )

    def navigate(self, session_id: str, url: str) -> Dict[str, Any]:
        return self._run_coro(self._async_navigate(session_id, url))

    def click(self, session_id: str, ref_id: Optional[int] = None, selector: Optional[str] = None, x: Optional[float] = None, y: Optional[float] = None, confirm_sensitive: bool = False, dry_run: bool = False) -> Dict[str, Any]:
        return self._run_coro(self._async_click(session_id=session_id, ref_id=ref_id, selector=selector, x=x, y=y, confirm_sensitive=confirm_sensitive, dry_run=dry_run))

    def type_text(self, session_id: str, text: str, ref_id: Optional[int] = None, selector: Optional[str] = None, clear_first: bool = False, press_enter: bool = False, dry_run: bool = False) -> Dict[str, Any]:
        return self._run_coro(self._async_type_text(session_id=session_id, text=text, ref_id=ref_id, selector=selector, clear_first=clear_first, press_enter=press_enter, dry_run=dry_run))

    def screenshot(self, session_id: str, output_path: Optional[str] = None, full_page: bool = False) -> Dict[str, Any]:
        return self._run_coro(self._async_screenshot(session_id=session_id, output_path=output_path, full_page=full_page))

    def list_sessions(self) -> List[Dict[str, Any]]:
        return self._run_coro(self._async_list_sessions())

    def close_session(self, session_id: Optional[str] = None) -> Dict[str, Any]:
        return self._run_coro(self._async_close_session(session_id))

    def close(self) -> None:
        """Tear down all sessions and shut down background Playwright loop."""
        try:
            self.close_session(None)
        except Exception as exc:
            logger.debug("Error closing sessions during teardown: %s", exc)
        with self._lock:
            if self._pw is not None and self._loop is not None and not self._loop.is_closed():
                try:
                    asyncio.run_coroutine_threadsafe(self._pw.stop(), self._loop).result(timeout=5.0)
                except Exception as exc:
                    logger.debug("Error stopping Playwright instance: %s", exc)
                self._pw = None
            if self._loop is not None and not self._loop.is_closed():
                try:
                    self._loop.call_soon_threadsafe(self._loop.stop)
                except Exception as exc:
                    logger.debug("Error stopping event loop: %s", exc)
                self._loop = None
