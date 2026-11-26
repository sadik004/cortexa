"""Forensic Ads Auditing Engine (Meta Pixel/CAPI + Google Ads Enhanced Conversions).

Implements:
- TelemetryPayloadGate wrapping DataQuarantineGate (zero class shadowing; beacons bypass 32-char HTML gate)
- AdsTelemetryIngestor with bounded memory (URL/asset pre-filter, max_body_bytes=65_536, max_events=2_000)
- Exact financial precision via Decimal(str(raw)) + ISO-4217 currency parity validation
- MetaCapiDeduplicationAuditor with O(1) dict/set lookups, Pixel<->CAPI parity, and clock-skew detection
- GoogleAdsEnhancedAuditor for GCLID/gbraid/wbraid persistence and SHA-256 Enhanced Conversions PII checks
- AdsAuditor deterministic facade using explicit now_ts clock injection (zero time.sleep, zero mocks)
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import json
import logging
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import parse_qs, urlparse

from cortexa.contracts.models import (
    AdsAuditSummary,
    CapiEvent,
    DeduplicationAuditReport,
    GoogleAdsEnhancedAuditReport,
    MonetaryAmount,
    NavigationStep,
    QuarantineReason,
    TelemetryKind,
    TelemetryRecord,
)
from cortexa.extraction.dataman_rag_chunker import DataQuarantineGate

_logger = logging.getLogger(__name__)

DEFAULT_ISO_4217_CURRENCIES: frozenset[str] = frozenset(
    {
        "AED",
        "AUD",
        "BDT",
        "BRL",
        "CAD",
        "CHF",
        "CNY",
        "DKK",
        "EUR",
        "GBP",
        "HKD",
        "IDR",
        "INR",
        "JPY",
        "KRW",
        "LKR",
        "MXN",
        "MYR",
        "NOK",
        "NPR",
        "NZD",
        "PHP",
        "PKR",
        "PLN",
        "SAR",
        "SEK",
        "SGD",
        "THB",
        "TRY",
        "USD",
        "VND",
        "ZAR",
    }
)

_IGNORED_ASSET_EXTENSIONS: Tuple[str, ...] = (
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".svg",
    ".ico",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".mp4",
    ".webm",
    ".mp3",
    ".css",
    ".map",
)

_BEACON_HOST_SUBSTRINGS: Tuple[str, ...] = (
    "facebook.com",
    "connect.facebook.net",
    "googleadservices.com",
    "doubleclick.net",
    "analytics.google.com",
    "google-analytics.com",
)

_BEACON_PATH_MARKERS: Tuple[str, ...] = (
    "/tr",
    "/g/collect",
    "/collect",
    "/pagead/conversion",
    "/pagead/1p-conversion",
    "/pagead/viewthroughconversion",
)

_CAPI_PATH_MARKERS: Tuple[str, ...] = (
    "/events",
    "/capi",
    "/conversions",
)

_TAG_CALL_PATTERN = re.compile(
    r"(?:fbq|gtag|dataLayer\.push)\s*\([^)]{0,512}\)",
    re.IGNORECASE,
)

_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_EMAIL_PLAINTEXT_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_PLAINTEXT_RE = re.compile(r"^\+?[0-9][0-9\-\s()]{6,18}[0-9]$")

_CLICK_ID_KEYS: Tuple[str, ...] = ("gclid", "gbraid", "wbraid")
_CLICK_ID_COOKIE_MAP: Dict[str, str] = {
    "_gcl_aw": "gclid",
    "_gcl_gb": "gbraid",
    "_gcl_dc": "gclid",
    "gclid": "gclid",
    "gbraid": "gbraid",
    "wbraid": "wbraid",
}
_ENHANCED_USER_DATA_KEYS: frozenset[str] = frozenset(
    {
        "em",
        "ph",
        "email",
        "phone_number",
        "sha256_email_address",
        "sha256_phone_number",
    }
)


def parse_decimal_amount(
    raw: int | float | str | Decimal | None,
) -> Tuple[Optional[Decimal], Optional[str]]:
    """Parse monetary value strictly into Decimal (converting float via str, rejecting bool/NaN/Inf)."""
    if raw is None:
        return None, None
    if isinstance(raw, bool):
        return None, "BOOLEAN_NOT_ALLOWED_AS_AMOUNT"
    if isinstance(raw, Decimal):
        if not raw.is_finite():
            return None, "NON_FINITE_DECIMAL"
        return raw, None
    try:
        dec = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError) as exc:
        return None, f"INVALID_DECIMAL:{exc}"
    if not dec.is_finite():
        return None, "NON_FINITE_DECIMAL"
    return dec, None


def normalize_currency(
    raw_currency: Optional[str],
    allowed_currencies: frozenset[str] = DEFAULT_ISO_4217_CURRENCIES,
) -> Tuple[Optional[str], Optional[str]]:
    """Normalize ISO-4217 currency code to 3-letter uppercase ASCII and validate membership."""
    if raw_currency is None:
        return None, None
    cleaned = str(raw_currency).strip().upper()
    if len(cleaned) != 3 or not cleaned.isascii() or not cleaned.isalpha():
        return None, f"INVALID_CURRENCY_FORMAT:{raw_currency!r}"
    if cleaned not in allowed_currencies:
        return None, f"UNSUPPORTED_CURRENCY:{cleaned}"
    return cleaned, None


def classify_telemetry_kind(url: str, status_code: int, content_type: str) -> TelemetryKind:
    """Classify HTTP/stream telemetry endpoint role before quarantine routing."""
    parsed = urlparse(url or "")
    host = (parsed.netloc or "").lower()
    path = (parsed.path or "").lower()
    ctype = (content_type or "").split(";", 1)[0].strip().lower()

    if "graph.facebook.com" in host or any(m in path for m in _CAPI_PATH_MARKERS):
        return TelemetryKind.CAPI_JSON
    if status_code == 204 or ctype == "image/gif":
        return TelemetryKind.BEACON
    if any(h in host for h in _BEACON_HOST_SUBSTRINGS) and any(
        path == m or path.startswith(f"{m}/") or path.startswith(m) for m in _BEACON_PATH_MARKERS
    ):
        return TelemetryKind.BEACON
    if any(path == m or path.startswith(f"{m}/") for m in _BEACON_PATH_MARKERS):
        return TelemetryKind.BEACON
    if ctype == "application/json" or ctype.endswith("+json"):
        return TelemetryKind.CAPI_JSON
    if ctype in ("text/html", "application/xhtml+xml"):
        return TelemetryKind.HTML_DOCUMENT
    return TelemetryKind.OTHER


def _is_heavy_ignored_asset(url: str, content_type: str) -> bool:
    """Pre-filter binary/static assets before decoding or retaining body bytes (WSL2 1.5 GB RAM safety)."""
    ctype = (content_type or "").split(";", 1)[0].strip().lower()
    if ctype == "image/gif":
        return False
    if ctype.startswith(("image/", "video/", "audio/", "font/")):
        return True
    if ctype == "text/css":
        return True
    path = (urlparse(url or "").path or "").lower()
    return path.endswith(_IGNORED_ASSET_EXTENSIONS)


def _decode_body_text(body: str | bytes) -> str:
    if isinstance(body, bytes):
        return body.decode("utf-8", errors="replace")
    return str(body)


def _extract_beacon_payload(url: str, content_type: str, body: str | bytes) -> Dict[str, Any]:
    """Extract query params and optional form/JSON body fields from a tracking beacon."""
    parsed = urlparse(url or "")
    params: Dict[str, Any] = {
        k: (v[0] if len(v) == 1 else list(v))
        for k, v in parse_qs(parsed.query, keep_blank_values=False).items()
    }
    ctype = (content_type or "").split(";", 1)[0].strip().lower()
    if ctype == "image/gif" or not body:
        return params

    text = _decode_body_text(body).strip()
    if not text:
        return params

    if ctype == "application/json" or text.startswith("{"):
        try:
            loaded = json.loads(text)
            if isinstance(loaded, dict):
                params.update(loaded)
        except json.JSONDecodeError as exc:
            _logger.debug("Non-JSON beacon body on %s: %s", url, exc)
    elif ctype == "application/x-www-form-urlencoded" or "=" in text:
        for k, v in parse_qs(text, keep_blank_values=False).items():
            params[k] = v[0] if len(v) == 1 else list(v)
    return params


class TelemetryPayloadGate:
    """Routes tracking beacons around HTML document quarantine while wrapping DataQuarantineGate cleanly."""

    def __init__(
        self,
        *,
        document_gate: Optional[DataQuarantineGate] = None,
        allowed_currencies: frozenset[str] = DEFAULT_ISO_4217_CURRENCIES,
    ) -> None:
        self._document_gate = document_gate or DataQuarantineGate()
        self.allowed_currencies = allowed_currencies

    def evaluate_payload(
        self,
        *,
        kind: TelemetryKind,
        url: str,
        status_code: int,
        content_type: str,
        body: str | bytes,
        raw_value: int | float | str | Decimal | None = None,
        raw_currency: Optional[str] = None,
    ) -> Tuple[bool, QuarantineReason, Any, Optional[MonetaryAmount]]:
        amount: Optional[MonetaryAmount] = None
        if raw_value is not None or raw_currency is not None:
            if raw_value is None or raw_currency is None:
                return False, QuarantineReason.CURRENCY_PARITY_MISMATCH, None, None
            dec_val, dec_err = parse_decimal_amount(raw_value)
            cur_code, cur_err = normalize_currency(raw_currency, self.allowed_currencies)
            if dec_err is not None or cur_err is not None or dec_val is None or cur_code is None:
                return False, QuarantineReason.CURRENCY_PARITY_MISMATCH, None, None
            if dec_val <= Decimal("0"):
                return False, QuarantineReason.CURRENCY_PARITY_MISMATCH, None, None
            amount = MonetaryAmount(value=dec_val, currency=cur_code)

        if kind == TelemetryKind.BEACON:
            if not (200 <= int(status_code) < 400 or int(status_code) == 204):
                return False, QuarantineReason.SOFT_BLOCK_DETECTED, None, amount
            beacon_data = _extract_beacon_payload(url, content_type, body)
            return True, QuarantineReason.NONE, beacon_data, amount

        text = _decode_body_text(body)

        if kind == TelemetryKind.CAPI_JSON:
            if int(status_code) in (401, 403, 429, 503):
                return False, QuarantineReason.SOFT_BLOCK_DETECTED, None, amount
            low = text.strip().lower()
            if any(tok in low for tok in self._document_gate._SOFT_BLOCK_TOKENS):
                return False, QuarantineReason.SOFT_BLOCK_DETECTED, None, amount
            try:
                parsed_json = json.loads(text)
            except json.JSONDecodeError as exc:
                _logger.warning("Quarantining unparsable CAPI JSON from %s: %s", url, exc)
                return False, QuarantineReason.NON_HTML_OR_UNPARSABLE_JSON, None, amount
            if not isinstance(parsed_json, (dict, list)) or len(parsed_json) == 0:
                return False, QuarantineReason.SCHEMA_MISMATCH, None, amount
            return True, QuarantineReason.NONE, parsed_json, amount

        if kind == TelemetryKind.HTML_DOCUMENT:
            price_probe = float(amount.value) if amount is not None else None
            is_clean, reason = self._document_gate.evaluate_payload(
                text, price_value=price_probe, status_code=int(status_code)
            )
            if not is_clean:
                if reason in ("HTTP_CHALLENGE_STATUS", "SILENT_SOFT_BLOCK_DETECTED"):
                    return False, QuarantineReason.SOFT_BLOCK_DETECTED, None, amount
                if reason == "POISONED_ZERO_PRICE":
                    return False, QuarantineReason.CURRENCY_PARITY_MISMATCH, None, amount
                return False, QuarantineReason.NON_HTML_OR_UNPARSABLE_JSON, None, amount
            matched_calls = _TAG_CALL_PATTERN.findall(text)[:64]
            return True, QuarantineReason.NONE, {"tag_calls": matched_calls}, amount

        if not (200 <= int(status_code) < 400):
            return False, QuarantineReason.NON_HTML_OR_UNPARSABLE_JSON, None, amount
        return True, QuarantineReason.NONE, text[:512], amount


class AdsTelemetryIngestor:
    """Bounded-memory streaming telemetry ingestor safe for 1.5 GB WSL2 containers."""

    def __init__(
        self,
        *,
        telemetry_gate: Optional[TelemetryPayloadGate] = None,
        max_body_bytes: int = 65_536,
        max_events: int = 2_000,
    ) -> None:
        if max_body_bytes < 1 or max_events < 1:
            raise ValueError("max_body_bytes and max_events must be >= 1")
        self.telemetry_gate = telemetry_gate or TelemetryPayloadGate()
        self.max_body_bytes = int(max_body_bytes)
        self.max_events = int(max_events)
        self._records: List[TelemetryRecord] = []
        self._dropped_events_count = 0
        self._truncated_records_count = 0

    def ingest(
        self,
        *,
        step: NavigationStep,
        status_code: int,
        content_type: str,
        body: str | bytes,
        url: Optional[str] = None,
        raw_value: int | float | str | Decimal | None = None,
        raw_currency: Optional[str] = None,
    ) -> Optional[TelemetryRecord]:
        target_url = url if url is not None else step.url
        if _is_heavy_ignored_asset(target_url, content_type):
            return None

        if len(self._records) >= self.max_events:
            self._dropped_events_count += 1
            return None

        kind = classify_telemetry_kind(target_url, int(status_code), content_type)
        raw_bytes = body if isinstance(body, bytes) else str(body).encode("utf-8", errors="replace")
        truncated = False
        bounded_body: str | bytes = body
        if len(raw_bytes) > self.max_body_bytes:
            truncated = True
            self._truncated_records_count += 1
            sliced = raw_bytes[: self.max_body_bytes]
            bounded_body = sliced if isinstance(body, bytes) else sliced.decode("utf-8", errors="replace")

        accepted, reason, payload, amount = self.telemetry_gate.evaluate_payload(
            kind=kind,
            url=target_url,
            status_code=int(status_code),
            content_type=content_type,
            body=bounded_body,
            raw_value=raw_value,
            raw_currency=raw_currency,
        )
        record = TelemetryRecord(
            step_index=step.step_index,
            url=target_url,
            ts=float(step.ts),
            kind=kind,
            status_code=int(status_code),
            content_type=str(content_type),
            payload=payload,
            amount=amount,
            truncated=truncated,
            quarantined=not accepted,
            quarantine_reason=reason,
        )
        self._records.append(record)
        return record

    @property
    def records(self) -> Tuple[TelemetryRecord, ...]:
        return tuple(self._records)

    @property
    def dropped_events_count(self) -> int:
        return self._dropped_events_count

    @property
    def truncated_records_count(self) -> int:
        return self._truncated_records_count


class MetaCapiDeduplicationAuditor:
    """Stateless O(N) auditor verifying Meta Pixel <-> CAPI event_id deduplication, currency parity, and clock skew."""

    def __init__(
        self,
        *,
        window_seconds: float = 86_400.0,
        max_clock_skew_seconds: float = 300.0,
    ) -> None:
        if window_seconds <= 0.0 or max_clock_skew_seconds < 0.0:
            raise ValueError("window_seconds must be > 0 and max_clock_skew_seconds must be >= 0")
        self.window_seconds = float(window_seconds)
        self.max_clock_skew_seconds = float(max_clock_skew_seconds)

    def audit(
        self,
        events: Sequence[CapiEvent],
        *,
        pixel_events: Sequence[CapiEvent] = (),
        now_ts: Optional[float] = None,
    ) -> DeduplicationAuditReport:
        seen_by_key: Dict[Tuple[str, str], CapiEvent] = {}
        duplicate_ids: List[str] = []
        duplicate_id_set: set[str] = set()
        currency_mismatches: List[str] = []
        currency_mismatch_set: set[str] = set()
        skewed_ids: List[str] = []
        skewed_id_set: set[str] = set()
        totals_by_currency: Dict[str, Decimal] = {}
        missing_event_id_count = 0
        unique_events = 0

        for ev in events:
            ev_id = (ev.event_id or "").strip() if ev.event_id is not None else ""
            if not ev_id:
                missing_event_id_count += 1
                unique_events += 1
                if ev.amount is not None:
                    cur = ev.amount.currency
                    totals_by_currency[cur] = totals_by_currency.get(cur, Decimal("0")) + ev.amount.value
                continue

            if now_ts is not None and abs(float(now_ts) - float(ev.event_time)) > self.window_seconds:
                if ev_id not in skewed_id_set:
                    skewed_id_set.add(ev_id)
                    skewed_ids.append(ev_id)

            dedup_key = (ev.event_name.strip().lower(), ev_id)
            prior = seen_by_key.get(dedup_key)
            if prior is not None and abs(float(ev.event_time) - float(prior.event_time)) <= self.window_seconds:
                if ev_id not in duplicate_id_set:
                    duplicate_id_set.add(ev_id)
                    duplicate_ids.append(ev_id)
                if (
                    prior.amount is not None
                    and ev.amount is not None
                    and prior.amount.currency != ev.amount.currency
                    and ev_id not in currency_mismatch_set
                ):
                    currency_mismatch_set.add(ev_id)
                    currency_mismatches.append(ev_id)
                continue

            seen_by_key[dedup_key] = ev
            unique_events += 1
            if ev.amount is not None:
                cur = ev.amount.currency
                totals_by_currency[cur] = totals_by_currency.get(cur, Decimal("0")) + ev.amount.value

        matched_ids: List[str] = []
        unmatched_pixel_ids: List[str] = []
        unmatched_capi_ids: List[str] = []

        if pixel_events:
            pixel_map: Dict[Tuple[str, str], CapiEvent] = {}
            for pev in pixel_events:
                pid = (pev.event_id or "").strip() if pev.event_id is not None else ""
                if pid:
                    pixel_map[(pev.event_name.strip().lower(), pid)] = pev

            for key, pev in pixel_map.items():
                cev = seen_by_key.get(key)
                if cev is not None:
                    matched_ids.append(key[1])
                    if abs(float(cev.event_time) - float(pev.event_time)) > self.max_clock_skew_seconds:
                        if key[1] not in skewed_id_set:
                            skewed_id_set.add(key[1])
                            skewed_ids.append(key[1])
                    if (
                        pev.amount is not None
                        and cev.amount is not None
                        and pev.amount.currency != cev.amount.currency
                        and key[1] not in currency_mismatch_set
                    ):
                        currency_mismatch_set.add(key[1])
                        currency_mismatches.append(key[1])
                else:
                    unmatched_pixel_ids.append(key[1])

            for key in seen_by_key:
                if key not in pixel_map:
                    unmatched_capi_ids.append(key[1])

        return DeduplicationAuditReport(
            total_events=len(events),
            unique_events=unique_events,
            duplicate_event_ids=tuple(duplicate_ids),
            missing_event_id_count=missing_event_id_count,
            currency_mismatches=tuple(currency_mismatches),
            totals_by_currency=totals_by_currency,
            matched_pixel_capi_ids=tuple(matched_ids),
            unmatched_pixel_ids=tuple(unmatched_pixel_ids),
            unmatched_capi_ids=tuple(unmatched_capi_ids),
            skewed_event_ids=tuple(skewed_ids),
        )


class GoogleAdsEnhancedAuditor:
    """Verifies GCLID/gbraid/wbraid survival across funnel steps and SHA-256 Enhanced Conversions PII hygiene."""

    @staticmethod
    def _extract_step_click_ids(step: NavigationStep) -> Dict[str, str]:
        found: Dict[str, str] = {}
        query_params = parse_qs(urlparse(step.url or "").query, keep_blank_values=False)
        for key in _CLICK_ID_KEYS:
            vals = query_params.get(key)
            if vals and vals[0].strip():
                found[key] = vals[0].strip()

        for ck_name, ck_val in step.cookies:
            canonical = _CLICK_ID_COOKIE_MAP.get(ck_name.strip().lower())
            if canonical and ck_val.strip() and canonical not in found:
                found[canonical] = ck_val.strip()

        for st_name, st_val in step.storage:
            canonical = _CLICK_ID_COOKIE_MAP.get(st_name.strip().lower())
            if canonical and st_val.strip() and canonical not in found:
                found[canonical] = st_val.strip()
        return found

    def audit(
        self,
        steps: Sequence[NavigationStep],
        *,
        records: Sequence[TelemetryRecord] = (),
        user_data_samples: Sequence[Mapping[str, Any]] = (),
    ) -> GoogleAdsEnhancedAuditReport:
        ordered_steps = sorted(steps, key=lambda s: s.step_index)
        initial_ids: Dict[str, str] = {}
        step_survival: List[Tuple[int, Tuple[str, ...]]] = []
        last_step_ids: Dict[str, str] = {}

        for idx, step in enumerate(ordered_steps):
            step_ids = self._extract_step_click_ids(step)
            if idx == 0:
                initial_ids = dict(step_ids)
            step_survival.append((step.step_index, tuple(sorted(step_ids.keys()))))
            last_step_ids = step_ids

        # Also harvest click IDs observed on conversion beacons in the final step
        if ordered_steps:
            final_idx = ordered_steps[-1].step_index
            for rec in records:
                if rec.step_index == final_idx and not rec.quarantined and isinstance(rec.payload, dict):
                    for key in _CLICK_ID_KEYS:
                        val = rec.payload.get(key)
                        if isinstance(val, str) and val.strip():
                            last_step_ids[key] = val.strip()

        persisted_ids = {k: last_step_ids[k] for k in sorted(initial_ids) if k in last_step_ids}
        lost_ids = tuple(k for k in sorted(initial_ids) if k not in persisted_ids)

        collected_samples: List[Mapping[str, Any]] = list(user_data_samples)
        for rec in records:
            if not rec.quarantined and isinstance(rec.payload, dict):
                ud = rec.payload.get("user_data")
                if isinstance(ud, Mapping):
                    collected_samples.append(ud)
                if any(k in rec.payload for k in _ENHANCED_USER_DATA_KEYS):
                    collected_samples.append(rec.payload)

        valid_sha256: List[str] = []
        invalid_sha256: List[str] = []
        pii_leaks: List[str] = []

        for sample in collected_samples:
            for key, raw_val in sample.items():
                k_low = str(key).strip().lower()
                if k_low not in _ENHANCED_USER_DATA_KEYS:
                    continue
                values = raw_val if isinstance(raw_val, (list, tuple)) else [raw_val]
                for item in values:
                    val_str = str(item).strip()
                    if not val_str:
                        continue
                    if _SHA256_HEX_RE.match(val_str):
                        valid_sha256.append(k_low)
                    elif _EMAIL_PLAINTEXT_RE.match(val_str) or _PHONE_PLAINTEXT_RE.match(val_str):
                        pii_leaks.append(k_low)
                    else:
                        invalid_sha256.append(k_low)

        passed = len(lost_ids) == 0 and len(invalid_sha256) == 0 and len(pii_leaks) == 0
        return GoogleAdsEnhancedAuditReport(
            initial_click_ids=tuple(sorted(initial_ids.items())),
            persisted_click_ids=tuple(sorted(persisted_ids.items())),
            lost_click_ids=lost_ids,
            step_survival=tuple(step_survival),
            valid_sha256_fields=tuple(valid_sha256),
            invalid_sha256_fields=tuple(invalid_sha256),
            unhashed_pii_leaks=tuple(pii_leaks),
            passed=passed,
        )


class AdsAuditor:
    """Deterministic orchestrator combining TelemetryPayloadGate, AdsTelemetryIngestor, Meta CAPI, and Google Ads auditors."""

    def __init__(
        self,
        *,
        ingestor: Optional[AdsTelemetryIngestor] = None,
        deduplicator: Optional[MetaCapiDeduplicationAuditor] = None,
        google_auditor: Optional[GoogleAdsEnhancedAuditor] = None,
    ) -> None:
        self.ingestor = ingestor or AdsTelemetryIngestor()
        self.deduplicator = deduplicator or MetaCapiDeduplicationAuditor()
        self.google_auditor = google_auditor or GoogleAdsEnhancedAuditor()

    def run_audit(
        self,
        *,
        steps: Sequence[NavigationStep],
        raw_events: Sequence[
            Tuple[
                NavigationStep,
                int,
                str,
                str | bytes,
                int | float | str | Decimal | None,
                Optional[str],
            ]
        ],
        capi_events: Sequence[CapiEvent],
        now_ts: float,
        pixel_events: Sequence[CapiEvent] = (),
        enhanced_user_data: Sequence[Mapping[str, Any]] = (),
    ) -> AdsAuditSummary:
        ordered_steps = tuple(sorted(steps, key=lambda s: s.step_index))
        for step, status_code, content_type, body, raw_value, raw_currency in raw_events:
            self.ingestor.ingest(
                step=step,
                status_code=status_code,
                content_type=content_type,
                body=body,
                raw_value=raw_value,
                raw_currency=raw_currency,
            )

        all_records = self.ingestor.records
        accepted_records = tuple(r for r in all_records if not r.quarantined)
        quarantined_records = tuple(r for r in all_records if r.quarantined)

        dedup_report = self.deduplicator.audit(
            capi_events,
            pixel_events=pixel_events,
            now_ts=float(now_ts),
        )
        google_report = self.google_auditor.audit(
            ordered_steps,
            records=all_records,
            user_data_samples=enhanced_user_data,
        )

        return AdsAuditSummary(
            steps=ordered_steps,
            accepted_records=accepted_records,
            quarantined_records=quarantined_records,
            dropped_events_count=self.ingestor.dropped_events_count,
            truncated_records_count=self.ingestor.truncated_records_count,
            deduplication=dedup_report,
            google_ads=google_report,
            audited_at_ts=float(now_ts),
        )
