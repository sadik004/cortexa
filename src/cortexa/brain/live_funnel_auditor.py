"""Live Funnel Forensic Auditor bridging Cortexa Stealth Playwright into AdsAuditor.

Strictly enforces:
- Single-Browser Multi-Context Pooling via PlaywrightBrowserPoolProvider
- FunnelAuditResourceFilter: allows all ad-tracking scripts/beacons & WAF scripts while aborting heavy media/fonts/CSS
- Zero magic sleeps (no time.sleep, no numeric asyncio.sleep, no wait_for_timeout)
- Zero silent exception swallowing (SWALLOW-001 compliant)
- Bounded memory (max_body_bytes=65_536, max_events=2_000) for 1.5 GB WSL2 RAM safety
"""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal
import json
import logging
import re
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import parse_qs, parse_qsl, urlencode, urlparse, urlsplit, urlunsplit

from cortexa.brain.ads_auditor import (
    AdsAuditor,
    AdsTelemetryIngestor,
    GdprConsentModeV2Auditor,
    GoogleAdsEnhancedAuditor,
    MetaCapiDeduplicationAuditor,
    MetaEmqScorer,
    classify_telemetry_kind,
    normalize_currency,
    parse_decimal_amount,
)
from cortexa.contracts.models import (
    AdsAuditSummary,
    CapiEvent,
    ConsentModeV2AuditReport,
    MonetaryAmount,
    NavigationStep,
    TelemetryKind,
    TelemetryRecord,
)
from cortexa.providers.live_providers import PlaywrightBrowserPoolProvider
from cortexa.transport.resource_blocker import BandwidthResourceBlocker

_logger = logging.getLogger(__name__)

_TRACKER_ALLOW_HOSTS: Tuple[str, ...] = (
    "facebook.com",
    "connect.facebook.net",
    "graph.facebook.com",
    "googletagmanager.com",
    "google-analytics.com",
    "analytics.google.com",
    "googleadservices.com",
    "doubleclick.net",
    "google.com",
    "analytics.tiktok.com",
    "static.klaviyo.com",
    "a.klaviyo.com",
    "stape.io",
)

_TRACKER_ALLOW_PATH_MARKERS: Tuple[str, ...] = (
    "/tr",
    "/g/collect",
    "/collect",
    "/pagead/",
    "/events",
    "/capi",
    "/gtm.js",
    "/gtag/js",
    "/fbevents.js",
)

_HEAVY_BLOCKED_TYPES: frozenset[str] = frozenset({"media", "font", "stylesheet"})
_HEAVY_BLOCKED_EXTENSIONS: Tuple[str, ...] = (
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".avif",
    ".ico",
    ".svg",
    ".mp4",
    ".webm",
    ".avi",
    ".mp3",
    ".wav",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".css",
)

_META_PIXEL_INIT_RE = re.compile(r"fbq\s*\(\s*['\"]init['\"]\s*,\s*['\"](\d{8,20})['\"]", re.IGNORECASE)
_GA4_ID_RE = re.compile(r"\b(G-[A-Z0-9]{6,14})\b")
_GTM_ID_RE = re.compile(r"\b(GTM-[A-Z0-9]{4,12})\b")


class FunnelAuditResourceFilter:
    """Aborts heavy non-tracking media/fonts/CSS while allowing all ad pixels, beacons, and WAF scripts."""

    def __init__(self) -> None:
        self.blocked_count = 0
        self.allowed_count = 0

    def should_block(self, url: str, resource_type: str = "document") -> bool:
        parsed = urlparse(url or "")
        host = (parsed.hostname or "").lower()
        path = (parsed.path or "").lower()
        rtype = (resource_type or "document").lower()
        low_url = (url or "").lower()

        # 1. Never block security/WAF challenge scripts
        if (
            any(tok in low_url for tok in BandwidthResourceBlocker.SECURITY_WHITELIST_TOKENS)
            or any(
                host == sw or host.endswith(f".{sw}")
                for sw in BandwidthResourceBlocker.SECURITY_WHITELIST_HOSTS
            )
        ):
            self.allowed_count += 1
            return False

        # 2. Never block ad tracking scripts, pixels, beacons, or CAPI endpoints
        if any(host == th or host.endswith(f".{th}") for th in _TRACKER_ALLOW_HOSTS):
            self.allowed_count += 1
            return False
        if any(marker in path for marker in _TRACKER_ALLOW_PATH_MARKERS):
            self.allowed_count += 1
            return False
        if rtype in ("document", "script", "xhr", "fetch", "ping", "beacon", "eventsource", "websocket"):
            self.allowed_count += 1
            return False

        # 3. Allow 1x1 tracking GIF hits regardless of host (first-party sGTM / Stape proxy beacons)
        if path.endswith(".gif"):
            self.allowed_count += 1
            return False

        # 4. Abort heavy unrelated media, fonts, stylesheets, and non-GIF images for 1.5 GB WSL2 safety
        if rtype in _HEAVY_BLOCKED_TYPES or rtype in ("image", "imageset"):
            self.blocked_count += 1
            return True
        if path.endswith(_HEAVY_BLOCKED_EXTENSIONS):
            self.blocked_count += 1
            return True

        self.allowed_count += 1
        return False


def inject_attribution_params(
    url: str,
    *,
    gclid: Optional[str] = "CORTEXA_TEST_GCLID",
    fbclid: Optional[str] = "CORTEXA_TEST_FBCLID",
    wbraid: Optional[str] = None,
) -> str:
    """Append synthetic attribution click IDs to entry URL without overwriting existing query params."""
    parts = urlsplit(url)
    existing = parse_qsl(parts.query, keep_blank_values=True)
    existing_keys = {k.lower() for k, _ in existing}

    to_add = [
        ("gclid", gclid),
        ("fbclid", fbclid),
        ("wbraid", wbraid),
    ]
    for key, val in to_add:
        if val and key not in existing_keys:
            existing.append((key, val))

    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(existing), parts.fragment))


def extract_tracking_ids(
    records: Sequence[TelemetryRecord],
    html_blobs: Sequence[str],
    script_urls: Sequence[str],
) -> Tuple[Tuple[str, ...], Tuple[str, ...], Tuple[str, ...]]:
    """Extract sorted unique Meta Pixel IDs, GA4 Measurement IDs, and GTM Container IDs."""
    pixel_ids: set[str] = set()
    ga4_ids: set[str] = set()
    gtm_ids: set[str] = set()

    for rec in records:
        parsed = urlparse(rec.url or "")
        q = parse_qs(parsed.query, keep_blank_values=False)
        if "facebook.com" in (parsed.netloc or "").lower() or parsed.path.lower().startswith("/tr"):
            for pid in q.get("id", []):
                if pid.isdigit():
                    pixel_ids.add(pid)
        if isinstance(rec.payload, dict):
            pid_val = rec.payload.get("id")
            if isinstance(pid_val, str) and pid_val.isdigit() and (
                "facebook" in (rec.url or "").lower() or "/tr" in (parsed.path or "").lower()
            ):
                pixel_ids.add(pid_val)
            tid_val = rec.payload.get("tid")
            if isinstance(tid_val, str):
                for m in _GA4_ID_RE.findall(tid_val):
                    ga4_ids.add(m)
        for m in _GA4_ID_RE.findall(rec.url or ""):
            ga4_ids.add(m)
        for m in _GTM_ID_RE.findall(rec.url or ""):
            gtm_ids.add(m)

    for src_url in script_urls:
        for m in _GA4_ID_RE.findall(src_url):
            ga4_ids.add(m)
        for m in _GTM_ID_RE.findall(src_url):
            gtm_ids.add(m)

    for html in html_blobs:
        for pid in _META_PIXEL_INIT_RE.findall(html):
            pixel_ids.add(pid)
        for m in _GA4_ID_RE.findall(html):
            ga4_ids.add(m)
        for m in _GTM_ID_RE.findall(html):
            gtm_ids.add(m)

    return tuple(sorted(pixel_ids)), tuple(sorted(ga4_ids)), tuple(sorted(gtm_ids))


_TRACKING_STORAGE_KEYS: Tuple[str, ...] = (
    "_fbp",
    "_fbc",
    "_ga",
    "_gcl_",
    "gclid",
    "gbraid",
    "wbraid",
    "_ttp",
)


def _is_tracking_storage_key(key: str) -> bool:
    kl = str(key).lower()
    return any(kl == p or kl.startswith(p) or p in kl for p in _TRACKING_STORAGE_KEYS)


@dataclass(frozen=True, slots=True)
class LiveFunnelAuditResult:
    target_url: str
    entry_url_with_params: str
    summary: AdsAuditSummary
    detected_pixel_ids: Tuple[str, ...]
    detected_ga4_ids: Tuple[str, ...]
    detected_gtm_ids: Tuple[str, ...]
    fbp_cookie_present: bool
    fbc_cookie_present: bool
    gcl_aw_cookie_present: bool
    blocked_heavy_assets: int
    captured_beacon_count: int
    script_urls_seen: Tuple[str, ...]
    markdown_report: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "target_url": self.target_url,
            "entry_url_with_params": self.entry_url_with_params,
            "detected_pixel_ids": list(self.detected_pixel_ids),
            "detected_ga4_ids": list(self.detected_ga4_ids),
            "detected_gtm_ids": list(self.detected_gtm_ids),
            "fbp_cookie_present": self.fbp_cookie_present,
            "fbc_cookie_present": self.fbc_cookie_present,
            "gcl_aw_cookie_present": self.gcl_aw_cookie_present,
            "blocked_heavy_assets": self.blocked_heavy_assets,
            "captured_beacon_count": self.captured_beacon_count,
            "script_urls_seen": list(self.script_urls_seen),
            "summary": self.summary.to_dict(),
            "markdown_report": self.markdown_report,
        }

    def to_compact_dict(
        self,
        include_records: bool = False,
        include_raw_storage: bool = False,
    ) -> Dict[str, Any]:
        compact_summary = self.summary.to_compact_dict(
            include_records=include_records,
            include_raw_storage=include_raw_storage,
        )
        if not include_raw_storage:
            for st in compact_summary.get("steps", []):
                st["cookies"] = [p for p in st.get("cookies", []) if _is_tracking_storage_key(p[0])]
                st["storage"] = [p for p in st.get("storage", []) if _is_tracking_storage_key(p[0])]
        return {
            "target_url": self.target_url,
            "entry_url_with_params": self.entry_url_with_params,
            "detected_pixel_ids": list(self.detected_pixel_ids),
            "detected_ga4_ids": list(self.detected_ga4_ids),
            "detected_gtm_ids": list(self.detected_gtm_ids),
            "tracking_ids": {
                "meta_pixel_ids": list(self.detected_pixel_ids),
                "ga4_ids": list(self.detected_ga4_ids),
                "gtm_ids": list(self.detected_gtm_ids),
            },
            "fbp_cookie_present": self.fbp_cookie_present,
            "fbc_cookie_present": self.fbc_cookie_present,
            "gcl_aw_cookie_present": self.gcl_aw_cookie_present,
            "blocked_heavy_assets": self.blocked_heavy_assets,
            "captured_beacon_count": self.captured_beacon_count,
            "summary": compact_summary,
            "markdown_report": self.markdown_report,
        }

    def model_dump(self) -> Dict[str, Any]:
        return self.to_dict()


def format_markdown_audit_report(
    *,
    target_url: str,
    summary: AdsAuditSummary,
    pixel_ids: Sequence[str],
    ga4_ids: Sequence[str],
    gtm_ids: Sequence[str],
    fbp_present: bool,
    fbc_present: bool,
    gcl_aw_present: bool,
    blocked_heavy_assets: int,
    captured_beacon_count: int,
) -> str:
    """Format a client-ready Forensic Ads & Tracking Audit Report in Markdown."""
    gads = summary.google_ads
    dedup = summary.deduplication
    findings: List[str] = []

    if not pixel_ids:
        findings.append("[WARN] No Meta Pixel ID detected on funnel steps.")
    elif len(pixel_ids) > 1:
        findings.append(f"[WARN] Multiple Meta Pixel IDs detected ({', '.join(pixel_ids)}) — verify intentional multi-pixel setup.")
    if pixel_ids and not fbp_present:
        findings.append("[FAIL] Meta `_fbp` browser cookie missing despite Meta Pixel presence.")
    if pixel_ids and not fbc_present:
        findings.append("[WARN] Meta `_fbc` click cookie not persisted from `fbclid` entry param.")
    if dedup.missing_event_id_count > 0:
        findings.append(f"[FAIL] {dedup.missing_event_id_count} Meta event(s) fired without `event_id` (CAPI deduplication broken).")
    if dedup.duplicate_event_ids:
        findings.append(f"[FAIL] Duplicate Meta `event_id` values detected: {', '.join(dedup.duplicate_event_ids)}.")
    if dedup.currency_mismatches:
        findings.append(f"[FAIL] Currency mismatch across duplicate/paired events: {', '.join(dedup.currency_mismatches)}.")
    if gads.lost_click_ids:
        findings.append(f"[FAIL] Google Ads click IDs dropped across funnel steps: {', '.join(gads.lost_click_ids)}.")
    if gads.unhashed_pii_leaks:
        findings.append(f"[CRITICAL] Unhashed PII leaked in Enhanced Conversions fields: {', '.join(gads.unhashed_pii_leaks)}.")
    if gads.invalid_sha256_fields:
        findings.append(f"[FAIL] Malformed SHA-256 hashes in Enhanced Conversions fields: {', '.join(gads.invalid_sha256_fields)}.")
    if summary.quarantined_records:
        reasons = sorted({r.quarantine_reason.value for r in summary.quarantined_records})
        findings.append(f"[QUARANTINED] {len(summary.quarantined_records)} payload(s) quarantined ({', '.join(reasons)}).")
    if not findings:
        findings.append("[PASS] No critical tracking, attribution, or PII hygiene violations detected.")

    lines = [
        f"# Cortexa Live Funnel Forensic Audit — {target_url}",
        "",
        "## 1. Detected Tracking Stack",
        f"- **Meta Pixel IDs:** {', '.join(pixel_ids) if pixel_ids else 'None detected'}",
        f"- **GA4 Measurement IDs:** {', '.join(ga4_ids) if ga4_ids else 'None detected'}",
        f"- **GTM Container IDs:** {', '.join(gtm_ids) if gtm_ids else 'None detected'}",
        f"- **Cookies:** `_fbp`={'OK' if fbp_present else 'MISSING'} | `_fbc`={'OK' if fbc_present else 'MISSING'} | `_gcl_aw`={'OK' if gcl_aw_present else 'MISSING'}",
        "",
        "## 2. Capture & Resource Telemetry",
        f"- **Funnel Steps Audited:** {len(summary.steps)}",
        f"- **Tracking Beacons Captured:** {captured_beacon_count}",
        f"- **Accepted / Quarantined Records:** {len(summary.accepted_records)} / {len(summary.quarantined_records)}",
        f"- **Heavy Non-Tracking Assets Aborted (RAM Saved):** {blocked_heavy_assets}",
        f"- **Dropped / Truncated Events:** {summary.dropped_events_count} / {summary.truncated_records_count}",
        "",
        "## 3. Attribution & Deduplication Summary",
        f"- **Meta Events Audited (Total / Unique):** {dedup.total_events} / {dedup.unique_events}",
        f"- **Google Ads Click IDs Initial -> Persisted:** {dict(gads.initial_click_ids)} -> {dict(gads.persisted_click_ids)}",
        f"- **Google Ads Enhanced Conversions Passed:** {gads.passed}",
        "",
        "## 4. Actionable Findings",
    ]
    for f in findings:
        lines.append(f"- {f}")
    return "\n".join(lines)


def _extract_pixel_event_from_record(rec: TelemetryRecord) -> Optional[CapiEvent]:
    """Convert a captured Meta Pixel `/tr` beacon record into a CapiEvent for deduplication auditing."""
    parsed = urlparse(rec.url or "")
    host = (parsed.netloc or "").lower()
    path = (parsed.path or "").lower()
    if not ("facebook.com" in host or path == "/tr" or path.startswith("/tr/")):
        return None
    if not isinstance(rec.payload, dict):
        return None

    ev_name = str(rec.payload.get("ev") or rec.payload.get("event_name") or "").strip()
    if not ev_name:
        return None
    raw_eid = rec.payload.get("eid") or rec.payload.get("event_id") or rec.payload.get("cd[event_id]")
    event_id = str(raw_eid).strip() if raw_eid is not None and str(raw_eid).strip() else None

    amount = rec.amount
    if amount is None:
        raw_val = rec.payload.get("cd[value]") or rec.payload.get("value")
        raw_cur = rec.payload.get("cd[currency]") or rec.payload.get("currency")
        if raw_val is not None and raw_cur is not None:
            dec_v, d_err = parse_decimal_amount(raw_val)
            cur_c, c_err = normalize_currency(str(raw_cur))
            if d_err is None and c_err is None and dec_v is not None and cur_c is not None and dec_v > Decimal("0"):
                amount = MonetaryAmount(value=dec_v, currency=cur_c)

    raw_pid = rec.payload.get("id")
    return CapiEvent(
        event_name=ev_name,
        event_time=float(rec.ts),
        event_id=event_id,
        amount=amount,
        source_url=rec.url,
        pixel_id=str(raw_pid) if raw_pid is not None else None,
        fbp=str(rec.payload["fbp"]) if rec.payload.get("fbp") else None,
        fbc=str(rec.payload["fbc"]) if rec.payload.get("fbc") else None,
        action_source="website",
    )


class LiveFunnelAuditor:
    """Runs live stealth Playwright funnel traversal and feeds real network/cookie telemetry into AdsAuditor."""

    def __init__(
        self,
        *,
        browser_provider: Optional[PlaywrightBrowserPoolProvider] = None,
        cdp_url: Optional[str] = None,
        shared_profile_dir: Optional[str] = None,
        headless: bool = True,
        timeout_ms: float = 15_000.0,
        max_body_bytes: int = 65_536,
        max_events: int = 2_000,
    ) -> None:
        self._owns_provider = browser_provider is None
        self._provider = browser_provider or PlaywrightBrowserPoolProvider(
            headless=headless,
            max_contexts=4,
            allow_images=False,
            timeout_ms=timeout_ms,
        )
        self.cdp_url = cdp_url
        self.shared_profile_dir = shared_profile_dir
        self.timeout_ms = float(timeout_ms)
        self.max_body_bytes = int(max_body_bytes)
        self.max_events = int(max_events)

    async def close(self) -> None:
        if self._owns_provider:
            await self._provider.close()

    def _resolve_cdp_endpoint(self) -> Optional[str]:
        if self.cdp_url:
            from cortexa.session.chrome_cdp_hub import validate_cdp_url

            return validate_cdp_url(self.cdp_url)
        if self.shared_profile_dir:
            from cortexa.session.chrome_cdp_hub import discover_running_hub

            ep = discover_running_hub(self.shared_profile_dir)
            if ep is not None:
                return ep.cdp_url
        return None

    async def audit_funnel_async(
        self,
        url: str,
        *,
        extra_step_urls: Sequence[str] = (),
        capi_events: Sequence[CapiEvent] = (),
        inject_test_click_ids: bool = True,
        test_gclid: str = "CORTEXA_TEST_GCLID",
        test_fbclid: str = "CORTEXA_TEST_FBCLID",
        test_wbraid: Optional[str] = None,
        wait_selector: Optional[str] = None,
        now_ts: Optional[float] = None,
    ) -> LiveFunnelAuditResult:
        entry_url = (
            inject_attribution_params(
                url,
                gclid=test_gclid,
                fbclid=test_fbclid,
                wbraid=test_wbraid,
            )
            if inject_test_click_ids
            else str(url)
        )
        step_urls: List[str] = [entry_url, *[str(u) for u in extra_step_urls]]

        resolved_cdp = await asyncio.to_thread(self._resolve_cdp_endpoint)
        cdp_pw: Any = None
        cdp_browser: Any = None
        attached_shared_context = False

        if resolved_cdp is not None:
            from cortexa.providers.live_providers import _async_playwright

            if _async_playwright is None:
                raise RuntimeError("Playwright async API unavailable for CDP funnel audit.")
            cdp_pw = await _async_playwright().start()
            cdp_browser = await cdp_pw.chromium.connect_over_cdp(resolved_cdp)
            existing_ctxs = cdp_browser.contexts
            if existing_ctxs:
                context = existing_ctxs[0]
                attached_shared_context = True
            else:
                context = await cdp_browser.new_context(viewport={"width": 1366, "height": 900})
        else:
            browser = await self._provider._ensure_browser()
            context = await browser.new_context(viewport={"width": 1366, "height": 900})
            await context.add_init_script(self._provider._build_stealth_init_script())

        res_filter = FunnelAuditResourceFilter()

        async def _route_handler(route: Any) -> None:
            req = route.request
            if res_filter.should_block(req.url, req.resource_type):
                await route.abort()
            else:
                await route.continue_()

        if not attached_shared_context:
            await context.route("**/*", _route_handler)

        ingestor = AdsTelemetryIngestor(
            max_body_bytes=self.max_body_bytes,
            max_events=self.max_events,
        )
        nav_steps: List[NavigationStep] = []
        html_blobs: List[str] = []
        script_urls: List[str] = []
        enhanced_user_data: List[Mapping[str, Any]] = []
        captured_capi_events: List[CapiEvent] = list(capi_events)
        current_step_ref: List[NavigationStep] = [
            NavigationStep(step_index=1, url=entry_url, ts=float(now_ts if now_ts is not None else time.time()))
        ]
        pending_tasks: List[asyncio.Task[Any]] = []
        event_seq = 0

        async def _capture_response(resp: Any) -> None:
            nonlocal event_seq
            try:
                r_url = str(resp.url)
                status = int(resp.status)
                headers = {str(k).lower(): str(v) for k, v in (resp.headers or {}).items()}
                ctype = headers.get("content-type", "")
                kind = classify_telemetry_kind(r_url, status, ctype)

                req_post = ""
                try:
                    raw_post = resp.request.post_data
                    if raw_post:
                        req_post = str(raw_post)
                except Exception as post_exc:
                    _logger.debug("Could not read request post_data for %s: %s", r_url, post_exc)

                body_payload: str | bytes = b""
                if kind == TelemetryKind.BEACON:
                    # Use request POST body when beacon returns HTTP 204 / 1x1 GIF
                    body_payload = req_post if req_post else b""
                elif kind == TelemetryKind.CAPI_JSON:
                    # Prioritize request POST body (Meta CAPI / sGTM payload lives in POST request)
                    if req_post:
                        body_payload = req_post
                    else:
                        try:
                            raw_bytes = await resp.body()
                            body_payload = raw_bytes[: self.max_body_bytes + 1]
                        except Exception as body_exc:
                            _logger.debug("Skipped unreadable CAPI response body for %s: %s", r_url, body_exc)
                            body_payload = b""
                elif kind == TelemetryKind.HTML_DOCUMENT:
                    try:
                        raw_bytes = await resp.body()
                        body_payload = raw_bytes[: self.max_body_bytes + 1]
                    except Exception as body_exc:
                        _logger.debug("Skipped unreadable response body for %s: %s", r_url, body_exc)
                        body_payload = req_post if req_post else b""
                else:
                    return

                step_ctx = current_step_ref[0]
                event_seq += 1
                ev_step = NavigationStep(
                    step_index=step_ctx.step_index,
                    url=r_url,
                    ts=step_ctx.ts + (event_seq * 0.001),
                    status_code=status,
                    content_type=ctype,
                )
                rec = ingestor.ingest(
                    step=ev_step,
                    status_code=status,
                    content_type=ctype,
                    body=body_payload,
                    url=r_url,
                )
                if rec is not None and rec.kind == TelemetryKind.CAPI_JSON and not rec.quarantined:
                    if isinstance(rec.payload, dict) and isinstance(rec.payload.get("data"), list):
                        url_pixel_match = re.search(r"/v\d+\.\d+/(\d{6,20})/events", r_url)
                        url_pixel_id = url_pixel_match.group(1) if url_pixel_match else None
                        top_pixel_id = rec.payload.get("pixel_id") or url_pixel_id
                        for item in rec.payload["data"]:
                            if isinstance(item, dict) and item.get("event_name"):
                                custom_data = item.get("custom_data") if isinstance(item.get("custom_data"), dict) else {}
                                user_data = item.get("user_data") if isinstance(item.get("user_data"), dict) else {}
                                item_amount: Optional[MonetaryAmount] = None
                                raw_val = custom_data.get("value")
                                raw_cur = custom_data.get("currency")
                                if raw_val is not None and raw_cur is not None:
                                    dec_val, dec_err = parse_decimal_amount(raw_val)
                                    cur_code, cur_err = normalize_currency(str(raw_cur))
                                    if dec_err is None and cur_err is None and dec_val is not None and cur_code is not None and dec_val > Decimal("0"):
                                        item_amount = MonetaryAmount(value=dec_val, currency=cur_code)
                                ev_pixel = item.get("pixel_id") or top_pixel_id
                                ev_fbp = user_data.get("fbp") or item.get("fbp")
                                ev_fbc = user_data.get("fbc") or item.get("fbc")
                                captured_capi_events.append(
                                    CapiEvent(
                                        event_name=str(item["event_name"]),
                                        event_time=float(item.get("event_time", ev_step.ts)),
                                        event_id=str(item["event_id"]) if item.get("event_id") else None,
                                        amount=item_amount,
                                        source_url=r_url,
                                        pixel_id=str(ev_pixel) if ev_pixel else None,
                                        fbp=str(ev_fbp) if ev_fbp else None,
                                        fbc=str(ev_fbc) if ev_fbc else None,
                                    )
                                )
            except Exception as cap_exc:
                _logger.warning("Response telemetry capture warning: %s", cap_exc)

        def _on_response(resp: Any) -> None:
            task = asyncio.create_task(_capture_response(resp))
            pending_tasks.append(task)

        page_ref: Any = None
        try:
            page = await context.new_page()
            page_ref = page
            if attached_shared_context:
                await page.route("**/*", _route_handler)
            page.on("response", _on_response)

            for idx, step_url in enumerate(step_urls, start=1):
                step_ts = float(now_ts if now_ts is not None else time.time()) + float(idx - 1)
                current_step_ref[0] = NavigationStep(step_index=idx, url=step_url, ts=step_ts)

                resp = await page.goto(step_url, wait_until="domcontentloaded", timeout=self.timeout_ms)
                try:
                    await page.wait_for_load_state("networkidle", timeout=min(5_000.0, self.timeout_ms))
                except Exception as idle_exc:
                    _logger.debug("Network idle settle window elapsed on %s: %s", step_url, type(idle_exc).__name__)
                try:
                    await page.wait_for_function("() => document.readyState === 'complete'", timeout=self.timeout_ms)
                except Exception as ready_exc:
                    _logger.debug("Document readyState wait elapsed on %s: %s", step_url, type(ready_exc).__name__)
                if wait_selector and idx == 1:
                    await page.wait_for_selector(wait_selector, timeout=self.timeout_ms)

                if pending_tasks:
                    await asyncio.gather(*pending_tasks, return_exceptions=True)
                    pending_tasks.clear()

                dom_html = (await page.content())[: self.max_body_bytes]
                html_blobs.append(dom_html)

                dom_meta = await page.evaluate(
                    """() => {
                        const scripts = Array.from(document.querySelectorAll('script[src]'))
                            .map(s => s.src || '').filter(Boolean).slice(0, 64);
                        const ls = [];
                        try {
                            for (let i = 0; i < Math.min(localStorage.length, 64); i++) {
                                const k = localStorage.key(i);
                                if (k) ls.push([k, String(localStorage.getItem(k) || '').slice(0, 256)]);
                            }
                        } catch (e) {}
                        const dl = [];
                        try {
                            if (Array.isArray(window.dataLayer)) {
                                for (const entry of window.dataLayer.slice(0, 32)) {
                                    if (entry && typeof entry === 'object') {
                                        dl.push(entry);
                                    }
                                }
                            }
                        } catch (e) {}
                        return { scripts, ls, dl };
                    }"""
                )
                for s_url in dom_meta.get("scripts", []):
                    if s_url not in script_urls:
                        script_urls.append(str(s_url))
                for dl_entry in dom_meta.get("dl", []):
                    if isinstance(dl_entry, dict):
                        if isinstance(dl_entry.get("user_data"), dict):
                            enhanced_user_data.append(dl_entry["user_data"])
                        else:
                            enhanced_user_data.append(dl_entry)

                raw_cookies = await context.cookies()
                cookie_tuples = tuple(
                    (str(c["name"]), str(c["value"])) for c in raw_cookies if c.get("name")
                )
                storage_tuples = tuple(
                    (str(pair[0]), str(pair[1]))
                    for pair in dom_meta.get("ls", [])
                    if isinstance(pair, (list, tuple)) and len(pair) == 2
                )
                status_now = int(resp.status) if resp is not None else 200
                ctype_now = str((resp.headers or {}).get("content-type", "text/html")) if resp is not None else "text/html"
                nav_steps.append(
                    NavigationStep(
                        step_index=idx,
                        url=str(page.url),
                        ts=step_ts,
                        status_code=status_now,
                        content_type=ctype_now,
                        cookies=cookie_tuples,
                        storage=storage_tuples,
                    )
                )

            all_cookies = await context.cookies()
            cookie_names = {str(c.get("name", "")).lower() for c in all_cookies}
            fbp_present = "_fbp" in cookie_names
            fbc_present = "_fbc" in cookie_names
            gcl_aw_present = "_gcl_aw" in cookie_names or "_gcl_gb" in cookie_names
        finally:
            for task in pending_tasks:
                if not task.done():
                    task.cancel()
            if pending_tasks:
                await asyncio.gather(*pending_tasks, return_exceptions=True)
                pending_tasks.clear()
            if attached_shared_context:
                if page_ref is not None and not page_ref.is_closed():
                    await page_ref.close()
            else:
                await context.close()
            if cdp_browser is not None:
                await cdp_browser.close()
            if cdp_pw is not None:
                await cdp_pw.stop()

        all_records = ingestor.records
        extracted_pixel_events: List[CapiEvent] = []
        for rec in all_records:
            if not rec.quarantined and rec.kind == TelemetryKind.BEACON:
                pev = _extract_pixel_event_from_record(rec)
                if pev is not None:
                    extracted_pixel_events.append(pev)

        audit_ts = float(now_ts if now_ts is not None else time.time())
        capi_for_audit = captured_capi_events if captured_capi_events else extracted_pixel_events
        pixel_for_audit = extracted_pixel_events if captured_capi_events else ()

        auditor = AdsAuditor(
            ingestor=ingestor,
            deduplicator=MetaCapiDeduplicationAuditor(),
            google_auditor=GoogleAdsEnhancedAuditor(),
        )
        summary = auditor.run_audit(
            steps=nav_steps,
            raw_events=(),
            capi_events=capi_for_audit,
            pixel_events=pixel_for_audit,
            enhanced_user_data=enhanced_user_data,
            now_ts=audit_ts,
        )

        pixel_ids, ga4_ids, gtm_ids = extract_tracking_ids(all_records, html_blobs, script_urls)
        beacon_count = sum(1 for r in all_records if r.kind == TelemetryKind.BEACON and not r.quarantined)
        report_md = format_markdown_audit_report(
            target_url=url,
            summary=summary,
            pixel_ids=pixel_ids,
            ga4_ids=ga4_ids,
            gtm_ids=gtm_ids,
            fbp_present=fbp_present,
            fbc_present=fbc_present,
            gcl_aw_present=gcl_aw_present,
            blocked_heavy_assets=res_filter.blocked_count,
            captured_beacon_count=beacon_count,
        )
        return LiveFunnelAuditResult(
            target_url=str(url),
            entry_url_with_params=entry_url,
            summary=summary,
            detected_pixel_ids=pixel_ids,
            detected_ga4_ids=ga4_ids,
            detected_gtm_ids=gtm_ids,
            fbp_cookie_present=fbp_present,
            fbc_cookie_present=fbc_present,
            gcl_aw_cookie_present=gcl_aw_present,
            blocked_heavy_assets=res_filter.blocked_count,
            captured_beacon_count=beacon_count,
            script_urls_seen=tuple(script_urls[:64]),
            markdown_report=report_md,
        )

    def audit_funnel(
        self,
        url: str,
        *,
        extra_step_urls: Sequence[str] = (),
        capi_events: Sequence[CapiEvent] = (),
        inject_test_click_ids: bool = True,
        test_gclid: str = "CORTEXA_TEST_GCLID",
        test_fbclid: str = "CORTEXA_TEST_FBCLID",
        test_wbraid: Optional[str] = None,
        wait_selector: Optional[str] = None,
        now_ts: Optional[float] = None,
    ) -> LiveFunnelAuditResult:
        """Synchronous convenience entrypoint safe inside or outside an active asyncio event loop."""

        async def _runner() -> LiveFunnelAuditResult:
            try:
                return await self.audit_funnel_async(
                    url,
                    extra_step_urls=extra_step_urls,
                    capi_events=capi_events,
                    inject_test_click_ids=inject_test_click_ids,
                    test_gclid=test_gclid,
                    test_fbclid=test_fbclid,
                    test_wbraid=test_wbraid,
                    wait_selector=wait_selector,
                    now_ts=now_ts,
                )
            finally:
                await self.close()

        try:
            asyncio.get_running_loop()
            in_running_loop = True
        except RuntimeError:
            in_running_loop = False

        if not in_running_loop:
            return asyncio.run(_runner())

        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, _runner()).result()

    async def audit_consent_pre_post_async(
        self,
        url: str,
        *,
        consent_accept_selector: Optional[str] = None,
        post_consent_wait_selector: Optional[str] = None,
    ) -> ConsentModeV2AuditReport:
        """Capture cookies, window.dataLayer, and tracking beacons BEFORE vs AFTER consent click."""
        res_filter = FunnelAuditResourceFilter()
        pre_beacons: List[str] = []
        post_beacons: List[str] = []
        phase_state = {"after_click": False}

        browser = await self._provider._ensure_browser()
        context = await browser.new_context(viewport={"width": 1366, "height": 900})
        await context.add_init_script(self._provider._build_stealth_init_script())
        try:
            page = await context.new_page()

            async def _route_handler(route: Any) -> None:
                req = route.request
                if res_filter.should_block(req.url, req.resource_type):
                    await route.abort()
                else:
                    await route.continue_()

            await page.route("**/*", _route_handler)

            def _on_request(req: Any) -> None:
                target_list = post_beacons if phase_state["after_click"] else pre_beacons
                if len(target_list) < self.max_events:
                    target_list.append(str(req.url))

            page.on("request", _on_request)

            await page.goto(str(url), wait_until="networkidle", timeout=self.timeout_ms)

            pre_cookie_objs = await context.cookies()
            pre_cookies = [str(c.get("name", "")) for c in pre_cookie_objs if c.get("name")]
            pre_datalayer: List[Any] = []
            try:
                raw_dl = await page.evaluate(
                    "() => Array.isArray(window.dataLayer) ? window.dataLayer.slice(0, 64) : []"
                )
                if isinstance(raw_dl, list):
                    pre_datalayer = raw_dl
            except Exception as exc:
                _logger.debug("Pre-consent dataLayer evaluation unavailable: %s", exc)

            clicked = False
            post_cookies: List[str] = []
            post_datalayer: List[Any] = []
            if consent_accept_selector:
                btn = page.locator(consent_accept_selector).first
                await btn.wait_for(state="visible", timeout=self.timeout_ms)
                phase_state["after_click"] = True
                await btn.click()
                clicked = True
                if post_consent_wait_selector:
                    await page.locator(post_consent_wait_selector).first.wait_for(
                        state="attached", timeout=self.timeout_ms
                    )
                await page.wait_for_load_state("networkidle", timeout=self.timeout_ms)

                post_cookie_objs = await context.cookies()
                post_cookies = [str(c.get("name", "")) for c in post_cookie_objs if c.get("name")]
                try:
                    raw_post_dl = await page.evaluate(
                        "() => Array.isArray(window.dataLayer) ? window.dataLayer.slice(0, 128) : []"
                    )
                    if isinstance(raw_post_dl, list):
                        post_datalayer = raw_post_dl
                except Exception as exc:
                    _logger.debug("Post-consent dataLayer evaluation unavailable: %s", exc)
        finally:
            await context.close()

        return GdprConsentModeV2Auditor().audit(
            pre_cookies=pre_cookies,
            pre_beacon_urls=pre_beacons,
            pre_datalayer=pre_datalayer,
            post_cookies=post_cookies,
            post_beacon_urls=post_beacons,
            post_datalayer=post_datalayer,
            consent_button_clicked=clicked,
        )

    def audit_consent_pre_post(
        self,
        url: str,
        *,
        consent_accept_selector: Optional[str] = None,
        post_consent_wait_selector: Optional[str] = None,
    ) -> ConsentModeV2AuditReport:
        """Synchronous entrypoint for GDPR Consent Mode v2 pre/post cookie & beacon audit."""

        async def _runner() -> ConsentModeV2AuditReport:
            try:
                return await self.audit_consent_pre_post_async(
                    url,
                    consent_accept_selector=consent_accept_selector,
                    post_consent_wait_selector=post_consent_wait_selector,
                )
            finally:
                await self.close()

        try:
            asyncio.get_running_loop()
            in_running_loop = True
        except RuntimeError:
            in_running_loop = False

        if not in_running_loop:
            return asyncio.run(_runner())

        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, _runner()).result()
