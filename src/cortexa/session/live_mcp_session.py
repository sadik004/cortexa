"""Live Interactive Chrome & Playwright Session Manager for Cortexa MCP Server."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
import math
import os
from pathlib import Path
import random
import re
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import parse_qs, urlparse
import urllib.request

from cortexa.contracts.exceptions import CortexaError, ProviderUnavailableError
from cortexa.distill.fit_markdown import FitMarkdownDistiller
from cortexa.kinematics.human_kinematics_verifier import (
    create_session_rng,
    fitts_steps_and_delays,
    human_pause_s,
    overshoot_waypoint,
)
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

_ACT_ID_RE = re.compile(r"(?:act[_=])(\d+)")
_CDP_DETACH_ERRORS = (BrokenPipeError, ConnectionResetError, OSError, RuntimeError)


def _extract_act_id(url: str) -> Optional[str]:
    """Extract numeric Meta Ad Account ID from ?act=... or act_... path."""
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    if "act" in qs and qs["act"]:
        digits = re.sub(r"\D", "", qs["act"][0])
        if digits:
            return digits
    match = _ACT_ID_RE.search(url)
    return match.group(1) if match else None


_DOM_SNAPSHOT_JS = """
() => {
    const q = 'a, button, input, textarea, select, details, summary, [role], [aria-haspopup], [onclick], [tabindex="0"], [contenteditable="true"], [contenteditable=""]';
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
            disabled: Boolean(el.disabled || el.getAttribute('aria-disabled') === 'true'),
            checked: Boolean(el.checked || el.getAttribute('aria-checked') === 'true'),
            expanded: el.getAttribute('aria-expanded') || '',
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
        force_reload: bool = False,
        account_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        sid = _validate_session_id(session_id)
        eff_blocked = list(blocked_domains or [])
        if url:
            _validate_navigation_url(url, eff_blocked)

        if cdp_url is not None and not self.allow_cdp:
            raise CortexaError("CDP connection is disabled for this tenant session.")

        if self._open_lock is None:
            self._open_lock = asyncio.Lock()

        target_host = urlparse(url).netloc.lower() if url else ""
        target_act = re.sub(r"\D", "", account_id) if account_id else (_extract_act_id(url) if url else None)

        def _spa_section_prefix(raw_url: str) -> Tuple[str, ...]:
            parts = tuple(seg for seg in urlparse(raw_url).path.lower().split("/") if seg)
            return parts[:2]

        def _same_spa_target(candidate_url: str) -> bool:
            if not target_host or urlparse(candidate_url).netloc.lower() != target_host:
                return False
            if target_act and _extract_act_id(candidate_url) != target_act:
                return False
            t_prefix = _spa_section_prefix(url) if url else ()
            if t_prefix:
                return _spa_section_prefix(candidate_url) == t_prefix
            return True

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
                cur_url = existing.page.url or ""
                same_spa = _same_spa_target(cur_url)
                reloaded = False
                if url and url != "https://localhost" and (force_reload or not same_spa):
                    await existing.page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    _validate_navigation_url(existing.page.url, existing.blocked_domains)
                    reloaded = True
                elif same_spa:
                    try:
                        await existing.page.bring_to_front()
                    except Exception as exc:
                        logger.debug("bring_to_front skipped on existing session: %s", exc)
                return {
                    "session_id": sid, "mode": existing.mode, "reused": True,
                    "reused_tab": same_spa, "reloaded": reloaded,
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

            reused_tab = False
            reloaded = False

            if is_cdp_live and target_cdp:
                try:
                    browser_obj = await pw.chromium.connect_over_cdp(target_cdp)
                    contexts = browser_obj.contexts
                    context_obj = contexts[0] if contexts else await browser_obj.new_context()
                    matched_page = None
                    if target_host:
                        for ctx in contexts:
                            for p in ctx.pages:
                                p_url = p.url or ""
                                if not _same_spa_target(p_url):
                                    continue
                                matched_page = p
                                break
                            if matched_page is not None:
                                context_obj = matched_page.context
                                break
                    if matched_page is not None:
                        page_obj = matched_page
                        reused_tab = True
                        try:
                            await page_obj.bring_to_front()
                        except Exception as exc:
                            logger.debug("bring_to_front skipped on matched CDP tab: %s", exc)
                    else:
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

            if url and url != "https://localhost" and (force_reload or not reused_tab):
                await page_obj.goto(url, wait_until="domcontentloaded", timeout=30000)
                _validate_navigation_url(page_obj.url, eff_blocked)
                reloaded = True

            session = LiveSession(
                session_id=sid, context=context_obj, page=page_obj, browser=browser_obj,
                mode=mode, profile_key=profile_key, profile_id=profile_id, blocked_domains=eff_blocked,
            )
            with self._lock:
                self._sessions[sid] = session
            return {
                "session_id": sid, "mode": mode, "reused": False,
                "reused_tab": reused_tab, "reloaded": reloaded,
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
        include_aria_tree: bool = False,
        max_aria_chars: int = 4_000,
    ) -> Dict[str, Any]:
        session = self._get_session_or_raise(session_id)
        session.last_active = time.time()
        page = session.page
        elements: List[Dict[str, Any]] = await page.evaluate(_DOM_SNAPSHOT_JS)
        session.indexed_elements = {int(el["ref_id"]): el for el in elements}
        summary_lines = []
        for el in elements:
            state_tags: List[str] = []
            if el.get("disabled"):
                state_tags.append("[disabled]")
            if el.get("checked"):
                state_tags.append("[checked]")
            expanded_val = str(el.get("expanded") or "").strip()
            if expanded_val:
                state_tags.append(f"[expanded={expanded_val}]")
            tag_suffix = (" " + " ".join(state_tags)) if state_tags else ""
            if el.get("ref_id") is not None:
                summary_lines.append(
                    f'[{el["ref_id"]}] <{el["tag"]}> "{el["text"]}"{tag_suffix}'
                )
            else:
                summary_lines.append(
                    f'<{el["tag"]}> "{el["text"]}" (selector="{el["selector"]}"){tag_suffix}'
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
        if include_aria_tree:
            raw_aria = ""
            try:
                raw_aria = str(await page.locator("body").aria_snapshot() or "")
            except Exception as exc:
                logging.getLogger(__name__).debug("ARIA snapshot unavailable: %s", exc)
                raw_aria = ""
            if max_aria_chars > 0 and len(raw_aria) > max_aria_chars:
                payload["aria_tree"] = raw_aria[:max_aria_chars]
                payload["aria_truncated"] = True
            else:
                payload["aria_tree"] = raw_aria
                payload["aria_truncated"] = False
        if include_elements:
            payload["elements"] = elements
        return payload

    async def _ensure_visual_cursor(self, page: Any) -> None:
        """Inject a non-intrusive visible mouse pointer & click ripple overlay for live viewing."""
        js = """() => {
          if (document.getElementById('__cortexa_cursor__')) return;
          const wrap = document.createElement('div');
          wrap.id = '__cortexa_cursor__';
          wrap.style.cssText = 'position:fixed;top:0;left:0;z-index:2147483647;pointer-events:none;transform:translate(-100px,-100px);transition:transform 0.04s linear;';
          wrap.innerHTML = '<svg width="24" height="24" viewBox="0 0 24 24" style="filter:drop-shadow(0 2px 4px rgba(0,0,0,0.45));"><path d="M3 2l7 19 3-7 7-3L3 2z" fill="#ff2d55" stroke="#ffffff" stroke-width="1.8"/></svg><div id="__cortexa_badge__" style="position:absolute;left:22px;top:16px;background:rgba(15,23,42,0.92);color:#fff;font:600 11px/1.2 system-ui,sans-serif;padding:3px 7px;border-radius:6px;white-space:nowrap;display:none;box-shadow:0 2px 8px rgba(0,0,0,0.35);"></div>';
          document.documentElement.appendChild(wrap);
          window.addEventListener('mousemove', (e) => {
            wrap.style.transform = `translate(${e.clientX}px, ${e.clientY}px)`;
          }, { passive: true });
          window.addEventListener('mousedown', (e) => {
            const r = document.createElement('div');
            r.style.cssText = `position:fixed;left:${e.clientX - 16}px;top:${e.clientY - 16}px;width:32px;height:32px;border-radius:50%;border:3px solid #ff2d55;pointer-events:none;z-index:2147483646;transform:scale(0.3);opacity:1;transition:transform 0.35s ease-out,opacity 0.35s ease-out;`;
            document.documentElement.appendChild(r);
            requestAnimationFrame(() => { r.style.transform = 'scale(1.8)'; r.style.opacity = '0'; });
            setTimeout(() => r.remove(), 400);
          }, { passive: true });
        }"""
        try:
            await page.evaluate(js)
        except Exception as exc:
            logger.debug("Visual cursor overlay injection skipped: %s", exc)

    async def _visual_cursor_badge(self, page: Any, x: float, y: float, label: str, color: str) -> None:
        js = """([x, y, label, color]) => {
          const wrap = document.getElementById('__cortexa_cursor__');
          const badge = document.getElementById('__cortexa_badge__');
          if (!wrap || !badge) return;
          wrap.style.transform = `translate(${x}px, ${y}px)`;
          badge.textContent = label;
          badge.style.borderLeft = `3px solid ${color}`;
          badge.style.display = 'block';
          clearTimeout(window.__cortexa_badge_t);
          window.__cortexa_badge_t = setTimeout(() => { badge.style.display = 'none'; }, 1800);
        }"""
        try:
            await page.evaluate(js, [x, y, label, color])
        except Exception as exc:
            logger.debug("Visual cursor badge skipped: %s", exc)

    async def _async_navigate(self, session_id: str, url: str) -> Dict[str, Any]:
        session = self._get_session_or_raise(session_id)
        session.last_active = time.time()
        _validate_navigation_url(url, session.blocked_domains)
        await session.page.goto(url, wait_until="domcontentloaded", timeout=30000)
        _validate_navigation_url(session.page.url, session.blocked_domains)
        return {"session_id": session.session_id, "status": "NAVIGATED", "url": session.page.url, "title": await session.page.title()}

    @staticmethod
    async def _resolve_visible_locator(page: Any, selector: str, *, timeout_ms: int = 8000) -> Any:
        """Prioritize the first visible matching element with bounded polling for lazy React mounts."""
        base = page.locator(selector)
        deadline = asyncio.get_running_loop().time() + (max(timeout_ms, 0) / 1000.0)
        while True:
            count = await base.count()
            for idx in range(min(count, 20)):
                candidate = base.nth(idx)
                try:
                    if await candidate.is_visible():
                        return candidate
                except Exception as exc:
                    logger.debug("Visibility check skipped for %s[%d]: %s", selector, idx, exc)
            if asyncio.get_running_loop().time() >= deadline:
                break
            await asyncio.sleep(0.12)
        return base.first

    async def _find_visible_rect(
        self,
        page: Any,
        css_selector: str,
        text_match: str,
        *,
        exact: bool = False,
        in_dialog: bool = False,
        pick_last: bool = False,
        smallest_box: bool = False,
    ) -> Optional[Dict[str, float]]:
        """Locate a visible, pointer-interactive DOM element (portal-safe) and return its rect.

        Scrolls the chosen element into the viewport center using behavior='instant'
        before reading the final bounding box to avoid mid-scroll coordinate drift.
        """
        js_find = """
        ({ selector, textMatch, exact, inDialog, pickLast, smallestBox }) => {
            const needle = (textMatch || '').replace(/\\u200b/g, '').trim().replace(/\\s+/g, ' ').toLowerCase();
            let roots = [document];
            if (inDialog) {
                const dialogs = Array.from(
                    document.querySelectorAll('[role="dialog"], [aria-modal="true"]')
                ).filter(d => {
                    const dr = d.getBoundingClientRect();
                    return dr.width > 0 && dr.height > 0;
                });
                if (dialogs.length === 0) return null;
                roots = [dialogs[dialogs.length - 1]];
            }

            const seen = new Set();
            const matches = [];
            for (const root of roots) {
                for (const el of root.querySelectorAll(selector)) {
                    if (seen.has(el)) continue;
                    seen.add(el);

                    const r = el.getBoundingClientRect();
                    if (r.width <= 0 || r.height <= 0) continue;

                    const style = window.getComputedStyle(el);
                    if (
                        style.visibility === 'hidden' ||
                        style.display === 'none' ||
                        parseFloat(style.opacity || '1') <= 0 ||
                        style.pointerEvents === 'none'
                    ) {
                        continue;
                    }

                    if (needle.length > 0) {
                        const raw = el.innerText || el.textContent || el.getAttribute('aria-label') || '';
                        const text = raw.replace(/\\u200b/g, '').trim().replace(/\\s+/g, ' ').toLowerCase();
                        const isMatch = exact ? text === needle : text.includes(needle);
                        if (!isMatch) continue;
                    }

                    matches.push({ el, area: r.width * r.height });
                }
            }

            if (matches.length === 0) return null;

            let chosen;
            if (smallestBox) {
                chosen = matches.reduce((best, cur) => (cur.area < best.area ? cur : best), matches[0]);
            } else if (pickLast) {
                chosen = matches[matches.length - 1];
            } else {
                chosen = matches[0];
            }

            chosen.el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });
            const finalRect = chosen.el.getBoundingClientRect();
            if (finalRect.width <= 0 || finalRect.height <= 0) return null;

            return {
                x: Number(finalRect.x),
                y: Number(finalRect.y),
                width: Number(finalRect.width),
                height: Number(finalRect.height),
            };
        }
        """
        result = await page.evaluate(
            js_find,
            {
                "selector": css_selector,
                "textMatch": text_match,
                "exact": exact,
                "inDialog": in_dialog,
                "pickLast": pick_last,
                "smallestBox": smallest_box,
            },
        )
        return result if isinstance(result, dict) else None

    @staticmethod
    def _human_inner_offset(box: Dict[str, float], rng: random.Random) -> Tuple[float, float]:
        """Pick a human-like target inside the inner 60% of a bounding box (0.2..0.8)."""
        rx = rng.uniform(0.2, 0.8)
        ry = rng.uniform(0.2, 0.8)
        return float(box["x"] + box["width"] * rx), float(box["y"] + box["height"] * ry)

    @staticmethod
    async def _get_viewport_size(page: Any) -> Tuple[float, float]:
        """Return current viewport (width, height) safely even on CDP-attached Chrome tabs."""
        vp = getattr(page, "viewport_size", None)
        if vp and vp.get("width") and vp.get("height"):
            return float(vp["width"]), float(vp["height"])
        dims = await page.evaluate("() => ({ w: window.innerWidth, h: window.innerHeight })")
        return float(dims["w"]), float(dims["h"])

    @staticmethod
    async def _find_scrollable_ancestor_center(loc: Any) -> Optional[Tuple[float, float]]:
        """Locate center of nearest scrollable React ancestor so WheelEvent scrolls the right pane."""
        result = await loc.evaluate(
            """(el) => {
                let cur = el.parentElement;
                while (cur && cur !== document.body) {
                    const style = window.getComputedStyle(cur);
                    const oy = style.overflowY;
                    if ((oy === 'auto' || oy === 'scroll' || oy === 'overlay')
                        && cur.scrollHeight > cur.clientHeight + 4) {
                        const r = cur.getBoundingClientRect();
                        if (r.width > 20 && r.height > 20) {
                            return { x: r.left + r.width * 0.5, y: r.top + r.height * 0.5 };
                        }
                    }
                    cur = cur.parentElement;
                }
                return null;
            }"""
        )
        if not result:
            return None
        return float(result["x"]), float(result["y"])

    @classmethod
    async def _human_scroll_to_locator(
        cls,
        page: Any,
        loc: Any,
        rng: random.Random,
        *,
        max_wheel_steps: int = 24,
        session: Optional[LiveSession] = None,
        timeout_ms: int = 8000,
    ) -> Dict[str, float]:
        """Scroll an element into view via authentic mouse WheelEvents with human pauses."""
        vp_w, vp_h = await cls._get_viewport_size(page)
        target_y = vp_h * rng.uniform(0.36, 0.60)
        margin_y = 28.0

        box = await loc.bounding_box(timeout=timeout_ms)
        if box is None:
            await loc.scroll_into_view_if_needed(timeout=min(timeout_ms, 3000))
            await asyncio.sleep(rng.uniform(0.10, 0.18))
            box = await loc.bounding_box(timeout=timeout_ms)
            if box is None:
                raise RuntimeError("Target locator has no bounding box after viewport recovery.")

        # Fast-path if already comfortably inside viewport
        if box["y"] >= margin_y and (box["y"] + box["height"]) <= (vp_h - margin_y):
            return box

        scroll_anchor = await cls._find_scrollable_ancestor_center(loc)
        if scroll_anchor is not None:
            anchor_x = max(16.0, min(vp_w - 16.0, scroll_anchor[0] + rng.uniform(-24.0, 24.0)))
            anchor_y = max(16.0, min(vp_h - 16.0, scroll_anchor[1] + rng.uniform(-24.0, 24.0)))
        else:
            anchor_x = vp_w * rng.uniform(0.42, 0.58)
            anchor_y = vp_h * rng.uniform(0.42, 0.58)
        await page.mouse.move(anchor_x, anchor_y)
        if session is not None:
            session.mouse_pos = (anchor_x, anchor_y)

        prev_y: Optional[float] = None
        stall_ticks = 0
        for _ in range(max_wheel_steps):
            elem_top = box["y"]
            elem_bottom = box["y"] + box["height"]
            elem_center_y = elem_top + (box["height"] / 2.0)
            delta_y = elem_center_y - target_y
            in_safe_viewport = elem_top >= margin_y and elem_bottom <= (vp_h - margin_y)
            if in_safe_viewport and abs(delta_y) <= max(56.0, vp_h * 0.16):
                break
            chunk_mag = min(abs(delta_y), rng.uniform(140.0, 320.0))
            dy = chunk_mag if delta_y > 0 else -chunk_mag
            await page.mouse.wheel(0.0, dy)
            await asyncio.sleep(rng.uniform(0.08, 0.22))
            next_box = await loc.bounding_box(timeout=timeout_ms)
            if next_box is None:
                break
            if prev_y is not None and abs(next_box["y"] - prev_y) < 1.5:
                stall_ticks += 1
                if stall_ticks >= 2:
                    box = next_box
                    break
            else:
                stall_ticks = 0
            prev_y = next_box["y"]
            box = next_box

        await asyncio.sleep(rng.uniform(0.08, 0.16))
        final_box = await loc.bounding_box(timeout=timeout_ms)
        return final_box if final_box is not None else box

    @staticmethod
    async def _verify_unoccluded_target(
        loc: Any,
        tx: float,
        ty: float,
        *,
        min_width: float = 10.0,
        min_height: float = 10.0,
    ) -> Dict[str, Any]:
        """Verify (tx, ty) hits loc (or its immediate interactive wrapper) and is not clipped/collapsed."""
        return await loc.evaluate(
            """(el, args) => {
                const { tx, ty, minW, minH } = args;
                const rect = el.getBoundingClientRect();
                if (rect.width < minW || rect.height < minH) {
                    return {
                        ok: false,
                        reason: `collapsed_or_tiny_bbox (${Math.round(rect.width)}x${Math.round(rect.height)})`,
                        hit_tag: '', hit_role: '', hit_text: '',
                        rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
                    };
                }
                if (tx < 0 || ty < 0 || tx > window.innerWidth || ty > window.innerHeight) {
                    return {
                        ok: false,
                        reason: `point_offscreen (${Math.round(tx)}, ${Math.round(ty)})`,
                        hit_tag: '', hit_role: '', hit_text: '',
                        rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
                    };
                }
                const style = window.getComputedStyle(el);
                if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') {
                    return {
                        ok: false,
                        reason: `css_hidden (display=${style.display}, vis=${style.visibility}, op=${style.opacity})`,
                        hit_tag: '', hit_role: '', hit_text: '',
                        rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
                    };
                }
                let anc = el.parentElement;
                while (anc && anc !== document.body && anc !== document.documentElement) {
                    const as = window.getComputedStyle(anc);
                    const clippedX = as.overflowX === 'hidden' || as.overflowX === 'clip';
                    const clippedY = as.overflowY === 'hidden' || as.overflowY === 'clip';
                    if (clippedX || clippedY) {
                        const ar = anc.getBoundingClientRect();
                        if ((clippedX && (tx < ar.left || tx > ar.right || ar.width < minW))
                            || (clippedY && (ty < ar.top || ty > ar.bottom || ar.height < minH))) {
                            return {
                                ok: false,
                                reason: `clipped_by_ancestor (<${anc.tagName.toLowerCase()}> ${Math.round(ar.width)}x${Math.round(ar.height)})`,
                                hit_tag: anc.tagName.toLowerCase(),
                                hit_role: anc.getAttribute('role') || '',
                                hit_text: '',
                                rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
                            };
                        }
                    }
                    anc = anc.parentElement;
                }
                const hit = document.elementFromPoint(tx, ty);
                if (!hit) {
                    return {
                        ok: false,
                        reason: 'elementFromPoint_null',
                        hit_tag: '', hit_role: '', hit_text: '',
                        rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
                    };
                }
                const hitTag = hit.tagName.toLowerCase();
                const hitRole = hit.getAttribute('role') || '';
                const hitText = (hit.innerText || hit.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim().slice(0, 60);
                if (hit === el || el.contains(hit)) {
                    return {
                        ok: true,
                        reason: 'direct_or_descendant_hit',
                        hit_tag: hitTag, hit_role: hitRole, hit_text: hitText,
                        rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
                    };
                }
                if (hit !== document.body && hit !== document.documentElement && hit.contains(el)) {
                    const hr = hit.getBoundingClientRect();
                    const hs = window.getComputedStyle(hit);
                    const isInteractive = Boolean(
                        hit.matches('button, a, label, [role="button"], [role="link"], [role="tab"], [role="menuitem"], [role="checkbox"], [role="option"], [tabindex]')
                        || hs.cursor === 'pointer'
                    );
                    const tightlyScoped = hr.width <= Math.max(rect.width * 3.5, 360) && hr.height <= Math.max(rect.height * 3.5, 96);
                    if (isInteractive && tightlyScoped) {
                        return {
                            ok: true,
                            reason: 'interactive_ancestor_hit',
                            hit_tag: hitTag, hit_role: hitRole, hit_text: hitText,
                            rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
                        };
                    }
                }
                const interactiveSel = 'button, a, label, [role="button"], [role="link"], [role="tab"], [role="menuitem"], [role="checkbox"], [role="option"], [tabindex]';
                const findInteractiveHost = (node) => {
                    let cur = node;
                    for (let depth = 0; depth < 8 && cur && cur !== document.body && cur !== document.documentElement; depth++) {
                        const cs = window.getComputedStyle(cur);
                        if (cur.matches(interactiveSel) || cs.cursor === 'pointer') {
                            return cur;
                        }
                        cur = cur.parentElement;
                    }
                    return null;
                };
                const elHost = findInteractiveHost(el);
                const hitHost = findInteractiveHost(hit);
                if (elHost && elHost === hitHost) {
                    const ehr = elHost.getBoundingClientRect();
                    if (ehr.width <= Math.max(rect.width * 3.5, 360) && ehr.height <= Math.max(rect.height * 3.5, 96)) {
                        return {
                            ok: true,
                            reason: 'shared_interactive_host_hit',
                            hit_tag: hitTag, hit_role: hitRole, hit_text: hitText,
                            rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
                        };
                    }
                }
                const hr = hit.getBoundingClientRect();
                const hsHit = window.getComputedStyle(hit);
                const hitTightlyScoped = hr.width <= Math.max(rect.width * 3.5, 360) && hr.height <= Math.max(rect.height * 3.5, 96);
                const hitEnclosesEl = hr.left <= rect.left + 2 && hr.right >= rect.right - 2 && hr.top <= rect.top + 2 && hr.bottom >= rect.bottom - 2;
                if (hsHit.cursor === 'pointer' && hitTightlyScoped && hitEnclosesEl && !hit.matches('input, [role="switch"], [role="checkbox"]')) {
                    const elAncestors = new Set();
                    let a = el.parentElement;
                    for (let d = 0; d < 8 && a && a !== document.body; d++) {
                        elAncestors.add(a);
                        a = a.parentElement;
                    }
                    let b = hit.parentElement;
                    for (let d = 0; d < 8 && b && b !== document.body; d++) {
                        if (elAncestors.has(b)) {
                            return {
                                ok: true,
                                reason: 'shared_pointer_row_overlay_hit',
                                hit_tag: hitTag, hit_role: hitRole, hit_text: hitText,
                                rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
                            };
                        }
                        b = b.parentElement;
                    }
                }
                return {
                    ok: false,
                    reason: `occluded_by_<${hitTag}>`,
                    hit_tag: hitTag, hit_role: hitRole, hit_text: hitText,
                    rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
                };
            }""",
            {"tx": tx, "ty": ty, "minW": min_width, "minH": min_height},
        )

    async def _async_human_wheel_scroll(
        self,
        session_id: str,
        delta_y: float,
        *,
        x: Optional[float] = None,
        y: Optional[float] = None,
        chunk_range: Tuple[float, float] = (110.0, 290.0),
        pause_range_s: Tuple[float, float] = (0.09, 0.24),
    ) -> Dict[str, Any]:
        """Bezier-move to (x, y) if provided, then dispatch randomized human WheelEvent chunks."""
        session = self._get_session_or_raise(session_id)
        session.last_active = time.time()
        page = session.page
        rng = random.Random()

        await self._ensure_visual_cursor(page)

        if x is not None and y is not None:
            tx = float(x) + rng.uniform(-8.0, 8.0)
            ty = float(y) + rng.uniform(-8.0, 8.0)
            vp_w, vp_h = await self._get_viewport_size(page)
            tx = max(12.0, min(vp_w - 12.0, tx))
            ty = max(12.0, min(vp_h - 12.0, ty))

            pts = CostelloSaccadicBezierEngine(seed=int(time.time() * 1000) % 100000).generate_saccadic_bezier(
                session.mouse_pos, (tx, ty), steps=10
            )
            for pt in pts:
                await page.mouse.move(pt.x, pt.y)
                await asyncio.sleep(rng.uniform(0.008, 0.022))
            session.mouse_pos = (tx, ty)

        remaining = float(delta_y)
        chunks_sent = 0
        total_scrolled = 0.0

        while abs(remaining) > 1.0:
            mag = min(abs(remaining), rng.uniform(chunk_range[0], chunk_range[1]))
            step_dy = mag if remaining > 0 else -mag
            await page.mouse.wheel(0.0, step_dy)
            remaining -= step_dy
            total_scrolled += step_dy
            chunks_sent += 1
            await asyncio.sleep(rng.uniform(pause_range_s[0], pause_range_s[1]))

        return {
            "status": "SCROLLED",
            "session_id": session.session_id,
            "total_delta_y": round(total_scrolled, 1),
            "chunks": chunks_sent,
            "cursor": (round(session.mouse_pos[0], 1), round(session.mouse_pos[1], 1)),
        }

    async def _async_hover(
        self,
        session_id: str,
        selector: Optional[str] = None,
        *,
        x: Optional[float] = None,
        y: Optional[float] = None,
        dwell_range_s: Tuple[float, float] = (0.45, 0.95),
        label: Optional[str] = None,
        timeout_ms: int = 8000,
    ) -> Dict[str, Any]:
        """Human-like Bezier hover with WheelEvent scroll, red cursor badge, and tooltip dwell."""
        if selector is None and (x is None or y is None):
            raise ValueError("Provide either 'selector' or both 'x' and 'y' coordinates for _async_hover.")
        session = self._get_session_or_raise(session_id)
        session.last_active = time.time()
        page = session.page
        rng = random.Random()

        if selector is not None:
            loc = await self._resolve_visible_locator(page, selector, timeout_ms=timeout_ms)
            try:
                box = await self._human_scroll_to_locator(page, loc, rng, session=session, timeout_ms=timeout_ms)
            except Exception as exc:
                logger.debug("WheelEvent scroll fallback for hover '%s': %s", selector, exc)
                box = await loc.bounding_box(timeout=timeout_ms)
            if not box:
                raise ValueError(f"Selector '{selector}' not visible or not found for hover.")
            tx, ty = self._human_inner_offset(box, rng)
            badge_label = label or f"HOVER: {selector[:38]}"
        else:
            assert x is not None and y is not None
            tx, ty = float(x), float(y)
            badge_label = label or f"HOVER: ({int(tx)}, {int(ty)})"

        await self._ensure_visual_cursor(page)
        await self._human_bezier_move(page, session, tx, ty, target_width_px=48.0, rng=rng)
        await self._visual_cursor_badge(page, tx, ty, badge_label, "#00d4ff")
        dwell_s = rng.uniform(dwell_range_s[0], dwell_range_s[1])
        await asyncio.sleep(dwell_s)
        session.mouse_pos = (tx, ty)
        return {"status": "HOVERED", "session_id": session.session_id, "x": tx, "y": ty, "dwell_s": round(dwell_s, 3)}

    async def _human_bezier_move(
        self,
        page: Any,
        session: Any,
        tx: float,
        ty: float,
        *,
        target_width_px: float = 48.0,
        rng: Optional[random.Random] = None,
    ) -> None:
        """Move cursor using Fitts's Law dynamic steps, log-normal dt, and ID>3.5 overshoot."""
        active_rng = rng or getattr(self, "_session_rng", None)
        if active_rng is None:
            active_rng = create_session_rng()
            self._session_rng = active_rng

        x0, y0 = session.mouse_pos
        dist = math.hypot(tx - x0, ty - y0)
        wp = overshoot_waypoint(x0, y0, tx, ty, target_width_px, active_rng)
        if wp is not None:
            ox, oy, corr_pause_s = wp
            steps1, delays1 = fitts_steps_and_delays(math.hypot(ox - x0, oy - y0), target_width_px, active_rng)
            pts1 = CostelloSaccadicBezierEngine(seed=active_rng.randint(1, 999999)).generate_saccadic_bezier(
                (x0, y0), (ox, oy), steps=steps1
            )
            for pt, dt_s in zip(pts1, delays1):
                await page.mouse.move(pt.x, pt.y)
                await asyncio.sleep(dt_s)
            await asyncio.sleep(corr_pause_s)
            pts2 = CostelloSaccadicBezierEngine(seed=active_rng.randint(1, 999999)).generate_saccadic_bezier(
                (ox, oy), (tx, ty), steps=8
            )
            for pt in pts2:
                await page.mouse.move(pt.x, pt.y)
                await asyncio.sleep(human_pause_s(12.0, 0.35, active_rng, min_ms=6.0, max_ms=26.0))
            return

        steps, delays = fitts_steps_and_delays(dist, target_width_px, active_rng)
        pts = CostelloSaccadicBezierEngine(seed=active_rng.randint(1, 999999)).generate_saccadic_bezier(
            (x0, y0), (tx, ty), steps=steps
        )
        for pt, dt_s in zip(pts, delays):
            await page.mouse.move(pt.x, pt.y)
            await asyncio.sleep(dt_s)

    async def _async_click(
        self,
        session_id: str,
        ref_id: Optional[int] = None,
        selector: Optional[str] = None,
        x: Optional[float] = None,
        y: Optional[float] = None,
        confirm_sensitive: bool = False,
        dry_run: bool = False,
        label: Optional[str] = None,
        timeout_ms: int = 8000,
    ) -> Dict[str, Any]:
        session = self._get_session_or_raise(session_id)
        session.last_active = time.time()
        page = session.page
        rng = random.Random()
        elem_text, elem_sel, target_desc = "", "", ""

        if ref_id is not None:
            elem = session.indexed_elements.get(int(ref_id))
            if not elem:
                raise ValueError(f"ref_id [{ref_id}] not found in latest snapshot of session '{session.session_id}'.")
            bbox = elem.get("bbox") or {}
            if bbox and float(bbox.get("width", 0)) > 4 and float(bbox.get("height", 0)) > 4:
                target_x, target_y = self._human_inner_offset(bbox, rng)
            else:
                target_x, target_y = float(elem["center_x"]), float(elem["center_y"])
            elem_text, elem_sel = str(elem.get("text", "")), str(elem.get("selector", ""))
            target_desc = f'[{ref_id}] <{elem.get("tag")}> "{elem_text}"'
        elif selector is not None:
            loc = await self._resolve_visible_locator(page, selector, timeout_ms=timeout_ms)
            try:
                box = await self._human_scroll_to_locator(page, loc, rng, session=session, timeout_ms=timeout_ms)
            except Exception as exc:
                logger.debug("WheelEvent scroll fallback for '%s': %s", selector, exc)
                box = await loc.bounding_box(timeout=timeout_ms)
            if not box:
                raise ValueError(f"Selector '{selector}' not visible or not found on page.")
            target_x, target_y = self._human_inner_offset(box, rng)
            if hasattr(loc, "evaluate"):
                hit_check = await self._verify_unoccluded_target(loc, target_x, target_y)
                if isinstance(hit_check, dict) and not hit_check.get("ok", True):
                    raise RuntimeError(
                        f"Refusing to click occluded/collapsed target '{selector}' at "
                        f"({target_x:.1f}, {target_y:.1f}): {hit_check.get('reason')} "
                        f"(elementFromPoint hit <{hit_check.get('hit_tag')}> '{hit_check.get('hit_text')}')"
                    )
            try:
                elem_text = (await loc.inner_text() or "").strip()
            except Exception:
                elem_text = str((await loc.get_attribute("aria-label")) or "").strip()
            elem_sel = selector
            target_desc = label or f'{selector} ("{elem_text}")'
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

        await self._ensure_visual_cursor(page)
        await self._human_bezier_move(page, session, target_x, target_y, target_width_px=48.0, rng=rng)
        await self._visual_cursor_badge(page, target_x, target_y, f"CLICK: {target_desc[:36]}", "#ff2d55")
        await asyncio.sleep(human_pause_s(360.0, 0.32, rng, min_ms=160.0, max_ms=780.0))
        click_hold_ms = human_pause_s(75.0, 0.28, rng, min_ms=42.0, max_ms=135.0) * 1000.0
        await page.mouse.click(target_x, target_y, delay=click_hold_ms)
        session.mouse_pos = (target_x, target_y)
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=2000)
        except Exception as exc:
            logger.debug("DOM settle wait timed out or skipped: %s", exc)
        return {"status": "CLICKED", "session_id": session.session_id, "target": target_desc, "x": target_x, "y": target_y, "url": page.url}

    async def _async_type_text(
        self, session_id: str, text: str, ref_id: Optional[int] = None, selector: Optional[str] = None,
        clear_first: bool = False, press_enter: bool = False, dry_run: bool = False,
        keystroke_seed: Optional[int] = None, confirm_sensitive: bool = False,
    ) -> Dict[str, Any]:
        session = self._get_session_or_raise(session_id)
        session.last_active = time.time()
        page = session.page
        if ref_id is not None and int(ref_id) not in session.indexed_elements:
            raise ValueError(f"ref_id [{ref_id}] not found in latest snapshot of session '{session.session_id}'.")
        if dry_run:
            return {"status": "DRY_RUN", "session_id": session.session_id, "text_length": len(text), "url": page.url}

        if ref_id is not None or selector is not None:
            await self._async_click(session_id, ref_id=ref_id, selector=selector, confirm_sensitive=confirm_sensitive)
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
                try:
                    await s.close(close_context=True)
                except _CDP_DETACH_ERRORS as exc:
                    logger.debug("Ignoring benign CDP detach error on close_all: %s", exc)
            pw_to_stop = None
            with self._lock:
                if not self._sessions and not self._persistent_contexts and self._pw is not None:
                    pw_to_stop = self._pw
                    self._pw = None
            if pw_to_stop is not None:
                try:
                    await pw_to_stop.stop()
                except _CDP_DETACH_ERRORS as exc:
                    logger.debug("Ignoring benign playwright stop error on close_all: %s", exc)
            if sys.platform == "win32":
                await asyncio.sleep(0.05)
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
            try:
                await s.close(close_context=should_close_ctx)
            except _CDP_DETACH_ERRORS as exc:
                logger.debug("Ignoring benign CDP detach error on %s: %s", sid, exc)
            pw_to_stop = None
            with self._lock:
                if not self._sessions and not self._persistent_contexts and self._pw is not None:
                    pw_to_stop = self._pw
                    self._pw = None
            if pw_to_stop is not None:
                try:
                    await pw_to_stop.stop()
                except _CDP_DETACH_ERRORS as exc:
                    logger.debug("Ignoring benign playwright stop error on %s: %s", sid, exc)
            if sys.platform == "win32":
                await asyncio.sleep(0.05)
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

    def get_session(self, session_id: str = "default") -> LiveSession:
        """Public accessor returning an active LiveSession or raising ValueError."""
        return self._get_session_or_raise(session_id)

    def open_session(
        self,
        url: str,
        session_id: Optional[str] = None,
        cdp_url: Optional[str] = None,
        user_data_dir: Optional[str] = None,
        headless: Optional[bool] = None,
        profile_id: str = "WIN11_CHROME124_NVIDIA",
        blocked_domains: Optional[List[str]] = None,
        force_reload: bool = False,
        account_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        return self._run_coro(
            self._async_open_session(
                url=url,
                session_id=session_id,
                cdp_url=cdp_url,
                user_data_dir=user_data_dir,
                headless=headless,
                profile_id=profile_id,
                blocked_domains=blocked_domains,
                force_reload=force_reload,
                account_id=account_id,
            )
        )

    def get_snapshot(
        self,
        session_id: str,
        max_markdown_chars: int = 6_000,
        include_elements: bool = False,
        include_aria_tree: bool = False,
        max_aria_chars: int = 4_000,
    ) -> Dict[str, Any]:
        return self._run_coro(
            self._async_get_snapshot(
                session_id,
                max_markdown_chars=max_markdown_chars,
                include_elements=include_elements,
                include_aria_tree=include_aria_tree,
                max_aria_chars=max_aria_chars,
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
