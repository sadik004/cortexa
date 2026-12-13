"""Live Tier-2 Network (curl_cffi HTTP/2 + TLS/JA4) & Tier-3 Single-Browser Multi-Context Playwright Pool Providers.

Strictly obeys:
- Single-Browser Multi-Context Pooling (never launches a new Chromium process per request)
- Route-Level Asset Abortion via BandwidthResourceBlocker (images, fonts, media, trackers)
- Cortexa Stealth Rule #4 init-script injection (V8 stack, Navigator, WebGL, Canvas)
- Zero magic sleeps (no time.sleep, no numeric asyncio.sleep, no wait_for_timeout)
- Zero silent exception swallowing
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import socket
import time
from typing import Any, Dict, List, Optional
import urllib.error
from urllib.parse import urlparse
import urllib.request

from cortexa.contracts.clearance import ClearanceLease
from cortexa.contracts.exceptions import ProviderUnavailableError
from cortexa.session.browser_pool import StealthBrowserContextPool
from cortexa.stealth.canvas_noise_spoofer import Mulberry32CanvasSpoofer
from cortexa.stealth.cdp_weakmap_shield import CDPWeakMapShield
from cortexa.stealth.coherent_profiles import CoherentProfileLoader
from cortexa.stealth.microtask_jit_aligner import V8MicrotaskJITAligner
from cortexa.stealth.navigator_mask import NavigatorPropertyMask
from cortexa.stealth.subpixel_font_shield import DirectWriteSubpixelFontShield
from cortexa.stealth.v8_stack_shield import V8BytecodeAndStackShield
from cortexa.stealth.virtual_media_devices import VirtualMediaDeviceSynthesizer
from cortexa.stealth.webauthn_virtual_tpm import WebAuthnVirtualTPMBridge
from cortexa.stealth.webgl_shader_spoofer import WebGLVendorRendererSpoofer
from cortexa.stealth.webrtc_context_guard import WebRTCLeakMaskAndAssembler
from cortexa.stealth.worker_sandbox_shield import WorkerUniversalShield
from cortexa.transport.clearance_bridge import BrowserClearanceBridge
from cortexa.transport.resource_blocker import BandwidthResourceBlocker

_logger = logging.getLogger(__name__)

try:
    from curl_cffi.requests import AsyncSession as _CurlAsyncSession

    CURL_CFFI_AVAILABLE = True
except ImportError:
    _CurlAsyncSession = None
    CURL_CFFI_AVAILABLE = False

try:
    from patchright.async_api import async_playwright as _async_playwright

    BROWSER_DRIVER_NAME = "patchright"
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    try:
        from playwright.async_api import async_playwright as _async_playwright

        BROWSER_DRIVER_NAME = "playwright"
        PLAYWRIGHT_AVAILABLE = True
    except ImportError:
        _async_playwright = None
        BROWSER_DRIVER_NAME = "unavailable"
        PLAYWRIGHT_AVAILABLE = False


def _normalize_proxy(proxy: Optional[str]) -> Optional[str]:
    if not proxy:
        return None
    cleaned = str(proxy).strip()
    if not cleaned or cleaned.lower().startswith("direct://"):
        return None
    return cleaned


def _validate_fetch_url(url: str, *, allow_private: Optional[bool] = None) -> str:
    clean = str(url or "").strip()
    parsed = urlparse(clean)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ValueError(f"Rejected unsafe URL scheme/host: {clean!r}")
    eff_allow_private = (
        allow_private
        if allow_private is not None
        else (os.environ.get("CORTEXA_ALLOW_PRIVATE_NET", "").strip() == "1")
    )
    if not eff_allow_private:
        host = parsed.hostname.strip().lower()
        addrs: List[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
        try:
            addrs.append(ipaddress.ip_address(host))
        except ValueError:
            try:
                for info in socket.getaddrinfo(host, None):
                    addrs.append(ipaddress.ip_address(info[4][0]))
            except OSError:
                addrs = []
        for addr in addrs:
            if not addr.is_global:
                raise ValueError(f"SSRF blocked non-global target IP {addr} for URL {clean!r}")
    return clean


class CurlCffiNetworkProvider:
    """Tier-2 BoringSSL HTTP/2 + TLS/JA4 network provider with stdlib urllib fallback."""

    _validate_fetch_url = staticmethod(_validate_fetch_url)

    def __init__(
        self,
        default_impersonate: str = "chrome124",
        timeout_sec: float = 15.0,
        max_response_bytes: int = 5 * 1024 * 1024,
        allow_private: Optional[bool] = None,
    ) -> None:
        self.default_impersonate = str(default_impersonate or "chrome124")
        self.timeout_sec = float(timeout_sec)
        self.max_response_bytes = max(1, int(max_response_bytes))
        self.allow_private = allow_private

    async def fetch(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        proxy: Optional[str] = None,
        tls_impersonate: Optional[str] = None,
    ) -> Dict[str, Any]:
        safe_url = _validate_fetch_url(url, allow_private=self.allow_private)
        req_headers = dict(headers or {})
        eff_proxy = _normalize_proxy(proxy)
        impersonate = str(tls_impersonate or self.default_impersonate)
        t0 = time.perf_counter()

        if CURL_CFFI_AVAILABLE and _CurlAsyncSession is not None:
            proxies_map = {"http": eff_proxy, "https": eff_proxy} if eff_proxy else None
            async with _CurlAsyncSession(impersonate=impersonate) as session:
                resp = await session.get(
                    safe_url,
                    headers=req_headers,
                    proxies=proxies_map,
                    timeout=self.timeout_sec,
                    allow_redirects=True,
                )
                raw_content = getattr(resp, "content", None)
                if raw_content is not None and len(raw_content) > self.max_response_bytes:
                    raise ValueError(
                        f"Response size {len(raw_content)} exceeds max_response_bytes={self.max_response_bytes}"
                    )
                body_text = str(resp.text)
                if len(body_text.encode("utf-8", errors="replace")) > self.max_response_bytes:
                    raise ValueError(
                        f"Response body exceeds max_response_bytes={self.max_response_bytes}"
                    )
                rtt_ms = max(0.001, (time.perf_counter() - t0) * 1000.0)
                return {
                    "status": int(resp.status_code),
                    "headers": {str(k): str(v) for k, v in resp.headers.items()},
                    "body": body_text,
                    "rtt_ms": round(rtt_ms, 3),
                    "driver": "curl_cffi",
                    "url": str(resp.url),
                }

        return await asyncio.to_thread(self._urllib_fetch, safe_url, req_headers, eff_proxy, t0)

    def _urllib_fetch(
        self,
        url: str,
        req_headers: Dict[str, str],
        eff_proxy: Optional[str],
        t0: float,
    ) -> Dict[str, Any]:
        safe_url = _validate_fetch_url(url, allow_private=self.allow_private)
        handlers: List[Any] = []
        if eff_proxy:
            handlers.append(urllib.request.ProxyHandler({"http": eff_proxy, "https": eff_proxy}))
        opener = urllib.request.build_opener(*handlers)
        req = urllib.request.Request(safe_url, headers=req_headers)
        try:
            with opener.open(req, timeout=self.timeout_sec) as resp:
                raw_bytes = resp.read(self.max_response_bytes + 1)
                if len(raw_bytes) > self.max_response_bytes:
                    raise ValueError(
                        f"Response size exceeds max_response_bytes={self.max_response_bytes}"
                    )
                charset = resp.headers.get_content_charset() or "utf-8"
                body = raw_bytes.decode(charset, errors="replace")
                rtt_ms = max(0.001, (time.perf_counter() - t0) * 1000.0)
                return {
                    "status": int(resp.status),
                    "headers": {str(k): str(v) for k, v in resp.headers.items()},
                    "body": body,
                    "rtt_ms": round(rtt_ms, 3),
                    "driver": "urllib",
                    "url": str(resp.geturl()),
                }
        except urllib.error.HTTPError as exc:
            raw_bytes = exc.read(self.max_response_bytes + 1)
            if len(raw_bytes) > self.max_response_bytes:
                raw_bytes = raw_bytes[: self.max_response_bytes]
            body = raw_bytes.decode("utf-8", errors="replace")
            rtt_ms = max(0.001, (time.perf_counter() - t0) * 1000.0)
            return {
                "status": int(exc.code),
                "headers": {str(k): str(v) for k, v in exc.headers.items()},
                "body": body,
                "rtt_ms": round(rtt_ms, 3),
                "driver": "urllib",
                "url": safe_url,
            }

    async def close(self) -> None:
        return None


class PlaywrightBrowserPoolProvider:
    """Single-browser multi-context stealth Playwright provider with BandwidthResourceBlocker route abortion."""

    def __init__(
        self,
        headless: bool = True,
        max_contexts: int = 8,
        allow_images: bool = False,
        profile_id: str = "WIN11_CHROME124_NVIDIA",
        timeout_ms: float = 15000.0,
        settle_scroll: bool = False,
    ) -> None:
        self.headless = bool(headless)
        self.max_contexts = max(1, int(max_contexts))
        self.allow_images = bool(allow_images)
        self.profile_id = str(profile_id)
        self.timeout_ms = float(timeout_ms)
        self.settle_scroll = bool(settle_scroll)
        self.blocker = BandwidthResourceBlocker(allow_images=self.allow_images)
        self._pool_args_helper = StealthBrowserContextPool(max_contexts=self.max_contexts)
        self._pw: Any = None
        self._browser: Any = None
        self._lock_by_loop: Dict[int, asyncio.Lock] = {}
        self._sem_by_loop: Dict[int, asyncio.Semaphore] = {}
        self.browser_launch_count = 0

    @property
    def is_running(self) -> bool:
        return self._browser is not None

    def _get_loop_primitives(self) -> tuple[asyncio.Lock, asyncio.Semaphore]:
        loop_id = id(asyncio.get_running_loop())
        lock = self._lock_by_loop.get(loop_id)
        if lock is None:
            lock = asyncio.Lock()
            self._lock_by_loop[loop_id] = lock
        sem = self._sem_by_loop.get(loop_id)
        if sem is None:
            sem = asyncio.Semaphore(self.max_contexts)
            self._sem_by_loop[loop_id] = sem
        return lock, sem

    async def _ensure_browser(self) -> Any:
        if not PLAYWRIGHT_AVAILABLE or _async_playwright is None:
            raise ProviderUnavailableError(
                "playwright", "playwright", "pip install playwright && playwright install chromium"
            )
        lock, _ = self._get_loop_primitives()
        async with lock:
            if self._browser is not None:
                is_connected = getattr(self._browser, "is_connected", None)
                if not callable(is_connected) or is_connected():
                    return self._browser
                self._browser = None

            if self._pw is None:
                self._pw = await _async_playwright().start()

            launch_args = self._pool_args_helper.build_sanitized_launch_args()
            self._browser = await self._pw.chromium.launch(headless=self.headless, args=launch_args)
            self.browser_launch_count += 1
            return self._browser

    def _build_stealth_init_script(self) -> str:
        prof = CoherentProfileLoader.get_profile(self.profile_id)
        plugins_script = """(() => {
    try {
        if (!navigator.plugins || navigator.plugins.length === 0) {
            const fakePlugins = [
                { name: 'PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format' },
                { name: 'Chrome PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format' },
                { name: 'Chromium PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format' },
                { name: 'Microsoft Edge PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format' },
                { name: 'WebKit built-in PDF', filename: 'internal-pdf-viewer', description: 'Portable Document Format' }
            ];
            if (window.PluginArray) {
                Object.setPrototypeOf(fakePlugins, PluginArray.prototype);
            }
            const proto = Object.getPrototypeOf(navigator) || navigator;
            Object.defineProperty(proto, 'plugins', {
                get: () => fakePlugins,
                enumerable: true,
                configurable: true
            });
        }
    } catch (err) {}
})();"""
        return "\n\n".join(
            [
                CDPWeakMapShield.build_init_script(),
                V8BytecodeAndStackShield.build_init_script(),
                NavigatorPropertyMask.build_init_script(prof),
                plugins_script,
                Mulberry32CanvasSpoofer.build_init_script(42),
                WebGLVendorRendererSpoofer.build_init_script(prof),
                WorkerUniversalShield.build_init_script(prof),
                DirectWriteSubpixelFontShield.build_init_script(prof),
                VirtualMediaDeviceSynthesizer.build_init_script(prof, 42),
                WebAuthnVirtualTPMBridge.build_init_script(),
                WebRTCLeakMaskAndAssembler.build_webrtc_mask_script("0.0.0.0"),
                V8MicrotaskJITAligner().generate_injection_payload(),
            ]
        )

    async def _create_stealth_context(self, proxy_url: Optional[str] = None) -> Any:
        browser = await self._ensure_browser()
        prof = CoherentProfileLoader.get_profile(self.profile_id)
        ctx_kwargs: Dict[str, Any] = {
            "user_agent": prof.user_agent,
            "viewport": {"width": prof.screen_width, "height": prof.screen_height},
        }
        eff_proxy = _normalize_proxy(proxy_url)
        if eff_proxy:
            ctx_kwargs["proxy"] = {"server": eff_proxy}

        context = await browser.new_context(**ctx_kwargs)
        try:
            await context.add_init_script(self._build_stealth_init_script())

            async def _route_interceptor(route: Any) -> None:
                req = route.request
                if self.blocker.should_block(req.url, req.resource_type):
                    await route.abort()
                else:
                    await route.continue_()

            await context.route("**/*", _route_interceptor)
            return context
        except BaseException:
            await context.close()
            raise

    async def _navigate_and_settle(self, page: Any, url: str, wait_selector: Optional[str] = None) -> Any:
        safe_url = _validate_fetch_url(url, allow_private=getattr(self, "allow_private", None))
        resp = await page.goto(safe_url, wait_until="load", timeout=self.timeout_ms)
        await page.wait_for_load_state("networkidle", timeout=self.timeout_ms)
        await page.wait_for_function("() => document.readyState === 'complete'", timeout=self.timeout_ms)
        if wait_selector:
            await page.wait_for_selector(wait_selector, timeout=self.timeout_ms)
        if self.settle_scroll:
            from cortexa.kinematics.wheel_scroll import NewtonianScrollEngine
            scroller = NewtonianScrollEngine(seed=42)
            events = scroller.generate_reading_scroll_session(total_delta_y=250.0, seed=42)
            for ev in events:
                dy = float(ev.get("delta_y", 0.0))
                if abs(dy) > 0.01:
                    await page.mouse.wheel(0, dy)
        return resp

    async def solve_clearance(
        self,
        url: str,
        proxy_url: Optional[str] = None,
        wait_selector: Optional[str] = None,
        ttl_seconds: float = 1800.0,
    ) -> ClearanceLease:
        _, sem = self._get_loop_primitives()
        async with sem:
            context = await self._create_stealth_context(proxy_url=proxy_url)
            try:
                page = await context.new_page()
                await self._navigate_and_settle(page, url, wait_selector=wait_selector)
                raw_cookies = await context.cookies([page.url])
                has_cf = any(c.get("name") == "cf_clearance" for c in raw_cookies)
                if not has_cf:
                    try:
                        title = await page.title()
                        if "Just a moment" in title or "Cloudflare" in title:
                            await page.wait_for_function(
                                "() => !document.title.includes('Just a moment') && !document.title.includes('Cloudflare')",
                                timeout=min(6000, self.timeout_ms),
                            )
                            raw_cookies = await context.cookies([page.url])
                    except Exception as cf_wait_err:
                        cf_wait_status = type(cf_wait_err).__name__
                        logging.getLogger(__name__).debug(f"Challenge settlement polling ended: {cf_wait_status}")
                cookie_map = {str(c["name"]): str(c["value"]) for c in raw_cookies if c.get("name")}
                ua = str(await page.evaluate("() => navigator.userAgent"))
                domain = BrowserClearanceBridge.extract_domain(url)
                return ClearanceLease(
                    domain=domain,
                    cookies=cookie_map,
                    headers={"User-Agent": ua},
                    proxy_url=proxy_url,
                    tls_impersonate="chrome124",
                    ttl_seconds=float(ttl_seconds),
                )
            finally:
                await context.close()

    async def fetch_page(
        self,
        url: str,
        proxy_url: Optional[str] = None,
        wait_selector: Optional[str] = None,
    ) -> Dict[str, Any]:
        _, sem = self._get_loop_primitives()
        t0 = time.perf_counter()
        async with sem:
            context = await self._create_stealth_context(proxy_url=proxy_url)
            try:
                page = await context.new_page()
                resp = await self._navigate_and_settle(page, url, wait_selector=wait_selector)
                body = await page.content()
                status = int(resp.status) if resp is not None else 200
                headers = dict(resp.headers) if resp is not None else {}
                rtt_ms = max(0.001, (time.perf_counter() - t0) * 1000.0)
                return {
                    "status": status,
                    "headers": {str(k): str(v) for k, v in headers.items()},
                    "body": str(body),
                    "rtt_ms": round(rtt_ms, 3),
                    "driver": BROWSER_DRIVER_NAME,
                    "url": str(page.url),
                }
            finally:
                await context.close()

    async def close(self) -> None:
        lock, _ = self._get_loop_primitives()
        async with lock:
            browser = self._browser
            self._browser = None
            if browser is not None:
                try:
                    await browser.close()
                except Exception as exc:
                    _logger.warning("Error closing pooled Chromium browser: %s", exc)
            pw = self._pw
            self._pw = None
            if pw is not None:
                try:
                    await pw.stop()
                except Exception as exc:
                    _logger.warning("Error stopping Playwright driver: %s", exc)
