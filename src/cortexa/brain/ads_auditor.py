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
    ConsentAuditSeverity,
    ConsentModeV2AuditReport,
    ConsentPhaseSnapshot,
    DeduplicationAuditReport,
    EmqGrade,
    GoogleAdsEnhancedAuditReport,
    MetaEmqScoreReport,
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

    if ctype in ("text/html", "application/xhtml+xml"):
        return TelemetryKind.HTML_DOCUMENT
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


_MULTIPART_FIELD_RE = re.compile(
    r'Content-Disposition:\s*form-data;\s*name="([^"]+)"\s*\r?\n\r?\n(.*?)(?=\r?\n--|\Z)',
    re.DOTALL | re.IGNORECASE,
)


def _extract_beacon_payload(url: str, content_type: str, body: str | bytes) -> Dict[str, Any]:
    """Extract query params and optional form/multipart/JSON request body fields from a tracking beacon."""
    parsed = urlparse(url or "")
    params: Dict[str, Any] = {
        k: (v[0] if len(v) == 1 else list(v))
        for k, v in parse_qs(parsed.query, keep_blank_values=False).items()
    }
    if not body:
        return params
    if isinstance(body, bytes) and body.startswith((b"GIF8", b"\x89PNG")):
        return params

    ctype = (content_type or "").split(";", 1)[0].strip().lower()
    text = _decode_body_text(body).strip()
    if not text or text.startswith("GIF8"):
        return params

    if ctype == "application/json" or text.startswith("{"):
        try:
            loaded = json.loads(text)
            if isinstance(loaded, dict):
                params.update(loaded)
        except json.JSONDecodeError as exc:
            _logger.debug("Non-JSON beacon body on %s: %s", url, exc)
    elif "Content-Disposition:" in text and "form-data;" in text:
        for field_name, field_val in _MULTIPART_FIELD_RE.findall(text):
            clean_val = field_val.strip()
            if field_name and clean_val:
                params[field_name] = clean_val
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
            if kind == TelemetryKind.CAPI_JSON:
                record = TelemetryRecord(
                    step_index=step.step_index,
                    url=target_url,
                    ts=float(step.ts),
                    kind=kind,
                    status_code=int(status_code),
                    content_type=str(content_type),
                    payload=None,
                    amount=None,
                    truncated=True,
                    quarantined=True,
                    quarantine_reason=QuarantineReason.OVERSIZED_BODY,
                )
                self._records.append(record)
                return record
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
        value_mismatches: List[str] = []
        value_mismatch_set: set[str] = set()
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
                if (
                    prior.amount is not None
                    and ev.amount is not None
                    and prior.amount.value != ev.amount.value
                    and ev_id not in value_mismatch_set
                ):
                    value_mismatch_set.add(ev_id)
                    value_mismatches.append(ev_id)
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
                    if (
                        pev.amount is not None
                        and cev.amount is not None
                        and pev.amount.value != cev.amount.value
                        and key[1] not in value_mismatch_set
                    ):
                        value_mismatch_set.add(key[1])
                        value_mismatches.append(key[1])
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
            value_mismatches=tuple(value_mismatches),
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

    def score_meta_emq(
        self,
        user_data: Mapping[str, Any],
        *,
        event_name: str = "Purchase",
    ) -> MetaEmqScoreReport:
        """Compute weighted Meta Event Match Quality (0.0-10.0) in Decimal."""
        return MetaEmqScorer().score(user_data, event_name=event_name)

    def audit_gdpr_consent(
        self,
        *,
        pre_cookies: Sequence[str],
        pre_beacon_urls: Sequence[str],
        pre_datalayer: Sequence[Any] = (),
        post_cookies: Sequence[str] = (),
        post_beacon_urls: Sequence[str] = (),
        post_datalayer: Sequence[Any] = (),
        consent_button_clicked: bool = False,
    ) -> ConsentModeV2AuditReport:
        """Run deterministic GDPR Consent Mode v2 pre-consent vs post-consent audit."""
        return GdprConsentModeV2Auditor().audit(
            pre_cookies=pre_cookies,
            pre_beacon_urls=pre_beacon_urls,
            pre_datalayer=pre_datalayer,
            post_cookies=post_cookies,
            post_beacon_urls=post_beacon_urls,
            post_datalayer=post_datalayer,
            consent_button_clicked=consent_button_clicked,
        )


_EMQ_PARAMETER_WEIGHTS: Dict[str, Decimal] = {
    "em": Decimal("2.5"),
    "ph": Decimal("2.0"),
    "fbc": Decimal("1.5"),
    "fbp": Decimal("1.2"),
    "external_id": Decimal("0.9"),
    "fn": Decimal("0.4"),
    "ln": Decimal("0.4"),
    "zp": Decimal("0.3"),
    "client_ip_address": Decimal("0.4"),
    "client_user_agent": Decimal("0.4"),
}

_EMQ_HASHED_FIELDS: frozenset[str] = frozenset({"em", "ph", "fn", "ln", "zp"})
_EMQ_UNHASHED_ONLY_FIELDS: frozenset[str] = frozenset(
    {"fbp", "fbc", "client_ip_address", "client_user_agent"}
)
_EMQ_HIGH_IMPACT_FIELDS: Tuple[str, ...] = ("em", "ph", "fbc", "fbp", "external_id")
_EMQ_KEY_ALIASES: Dict[str, str] = {
    "em": "em",
    "sha256_email_address": "em",
    "email": "em",
    "ph": "ph",
    "sha256_phone_number": "ph",
    "phone": "ph",
    "phone_number": "ph",
    "fbc": "fbc",
    "fbp": "fbp",
    "external_id": "external_id",
    "fn": "fn",
    "first_name": "fn",
    "ln": "ln",
    "last_name": "ln",
    "zp": "zp",
    "zip": "zp",
    "postal_code": "zp",
    "client_ip_address": "client_ip_address",
    "ip": "client_ip_address",
    "client_user_agent": "client_user_agent",
    "ua": "client_user_agent",
}
_CONVERSION_TARGET_EVENTS: frozenset[str] = frozenset(
    {"purchase", "lead", "completeregistration", "initiatecheckout"}
)


class MetaEmqScorer:
    """Deterministic weighted Meta Event Match Quality (EMQ 0.0-10.0) scorer in Decimal.

    Heaviest weights on SHA-256 `em` (2.5) and `ph` (2.0), followed by `fbc` (1.5),
    `fbp` (1.2), `external_id` (0.9), `fn`/`ln`/`zp` (0.4/0.4/0.3), and
    `client_ip_address`/`client_user_agent` (0.4/0.4), summing strictly to 10.0.
    """

    FAIL_THRESHOLD = Decimal("6.0")
    PASS_THRESHOLD = Decimal("8.0")
    MAX_SCORE = Decimal("10.0")

    def score(
        self,
        user_data: Mapping[str, Any],
        *,
        event_name: str = "Purchase",
    ) -> MetaEmqScoreReport:
        normalized: Dict[str, List[str]] = {}
        for raw_key, raw_val in user_data.items():
            canonical = _EMQ_KEY_ALIASES.get(str(raw_key).strip().lower())
            if canonical is None or raw_val is None:
                continue
            vals = raw_val if isinstance(raw_val, (list, tuple, set)) else [raw_val]
            bucket = normalized.setdefault(canonical, [])
            for item in vals:
                cleaned = str(item).strip()
                if cleaned:
                    bucket.append(cleaned)

        total_score = Decimal("0.0")
        matched: List[str] = []
        awarded: List[Tuple[str, str]] = []
        unhashed_pii: List[str] = []
        invalid_hashes: List[str] = []
        hashed_unhashable: List[str] = []
        findings: List[str] = []

        for param, weight in _EMQ_PARAMETER_WEIGHTS.items():
            values = normalized.get(param, [])
            if not values:
                continue

            if param in _EMQ_HASHED_FIELDS:
                has_valid_hash = False
                for v in values:
                    if _SHA256_HEX_RE.match(v):
                        has_valid_hash = True
                    elif (
                        param in {"em", "ph"}
                        and (_EMAIL_PLAINTEXT_RE.match(v) or _PHONE_PLAINTEXT_RE.match(v))
                    ):
                        if param not in unhashed_pii:
                            unhashed_pii.append(param)
                    else:
                        if param not in invalid_hashes:
                            invalid_hashes.append(param)

                if has_valid_hash:
                    total_score += weight
                    matched.append(param)
                    awarded.append((param, str(weight)))
            elif param in _EMQ_UNHASHED_ONLY_FIELDS:
                has_valid_raw = any(not _SHA256_HEX_RE.match(v) for v in values)
                if not has_valid_raw:
                    if param not in invalid_hashes:
                        invalid_hashes.append(param)
                    if param not in hashed_unhashable:
                        hashed_unhashable.append(param)
                else:
                    total_score += weight
                    matched.append(param)
                    awarded.append((param, str(weight)))
            else:
                total_score += weight
                matched.append(param)
                awarded.append((param, str(weight)))

        quantized = min(total_score, self.MAX_SCORE).quantize(Decimal("0.1"))
        if quantized < self.FAIL_THRESHOLD:
            grade = EmqGrade.FAIL
        elif quantized < self.PASS_THRESHOLD:
            grade = EmqGrade.WARN
        else:
            grade = EmqGrade.PASS

        matched_set = set(matched)
        missing_high_impact = tuple(
            p for p in _EMQ_HIGH_IMPACT_FIELDS if p not in matched_set
        )

        if unhashed_pii:
            findings.append(
                f"[CRITICAL] Unhashed plaintext PII in Meta user_data ({', '.join(unhashed_pii)}): "
                "must be lowercase SHA-256 hex (0.0 EMQ credit awarded)."
            )
        if hashed_unhashable:
            findings.append(
                f"[CRITICAL] Unhashable Meta user_data fields were SHA-256 hashed ({', '.join(hashed_unhashable)}): "
                "fbp, fbc, client_ip_address, and client_user_agent MUST remain raw/unhashed (0.0 EMQ credit awarded)."
            )
        if invalid_hashes:
            findings.append(
                f"[WARN] Malformed non-SHA256 hash values in Meta user_data ({', '.join(invalid_hashes)})."
            )
        if grade == EmqGrade.FAIL:
            findings.append(
                f"[FAIL] Meta EMQ score {quantized}/10.0 on '{event_name}' is below 6.0 threshold."
            )
        elif grade == EmqGrade.WARN:
            findings.append(
                f"[WARN] Meta EMQ score {quantized}/10.0 on '{event_name}' is below 8.0 target."
            )
        if event_name.strip().lower() in _CONVERSION_TARGET_EVENTS and quantized < self.PASS_THRESHOLD:
            findings.append(
                f"[ACTION] '{event_name}' requires EMQ >= 8.0; add missing high-impact keys: "
                f"{', '.join(missing_high_impact) if missing_high_impact else 'improve hash quality'}."
            )

        return MetaEmqScoreReport(
            event_name=str(event_name),
            score=quantized,
            max_score=self.MAX_SCORE,
            grade=grade,
            matched_parameters=tuple(matched),
            missing_high_impact_parameters=missing_high_impact,
            unhashed_pii_fields=tuple(unhashed_pii),
            invalid_hash_fields=tuple(invalid_hashes),
            parameter_weights_awarded=tuple(sorted(awarded)),
            findings=tuple(findings),
        )


_MARKETING_COOKIE_EXACT: frozenset[str] = frozenset(
    {"_fbp", "_fbc", "_ga", "_gid", "_gcl_aw", "_gcl_gb", "_gcl_dc", "_ttp", "_tt_enable_cookie"}
)
_MARKETING_COOKIE_PREFIXES: Tuple[str, ...] = ("_ga_", "_gcl_")

_CONSENT_TRACKING_HOSTS: Tuple[str, ...] = (
    "facebook.com",
    "google-analytics.com",
    "analytics.google.com",
    "googleadservices.com",
    "analytics.tiktok.com",
)
_CONSENT_TRACKING_PATHS: Tuple[str, ...] = (
    "/tr",
    "/g/collect",
    "/pagead/conversion",
    "/pagead/1p-conversion",
    "/tiktok/track",
)
_CONSENT_V2_KEYS: frozenset[str] = frozenset(
    {"ad_storage", "analytics_storage", "ad_user_data", "ad_personalization"}
)


class GdprConsentModeV2Auditor:
    """Forensic GDPR Consent Mode v2 pre-consent vs post-consent compliance auditor."""

    @staticmethod
    def is_marketing_cookie(name: str) -> bool:
        clean = str(name).strip().lower()
        if clean in _MARKETING_COOKIE_EXACT:
            return True
        return any(clean.startswith(prefix) for prefix in _MARKETING_COOKIE_PREFIXES)

    @staticmethod
    def is_tracking_beacon_url(url: str) -> bool:
        parsed = urlparse(str(url or ""))
        host = (parsed.hostname or "").lower()
        path = (parsed.path or "").lower()
        if any(host == h or host.endswith(f".{h}") for h in _CONSENT_TRACKING_HOSTS):
            return True
        return any(path == p or path.startswith(f"{p}/") for p in _CONSENT_TRACKING_PATHS)

    @staticmethod
    def extract_gcs_gcd(beacon_urls: Sequence[str]) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
        gcs_seen: List[str] = []
        gcd_seen: List[str] = []
        for url in beacon_urls:
            q = parse_qs(urlparse(str(url or "")).query, keep_blank_values=False)
            for val in q.get("gcs", ()):
                if val and val not in gcs_seen:
                    gcs_seen.append(val)
            for val in q.get("gcd", ()):
                if val and val not in gcd_seen:
                    gcd_seen.append(val)
        return tuple(gcs_seen), tuple(gcd_seen)

    @staticmethod
    def extract_datalayer_consent(
        datalayer: Sequence[Any],
    ) -> Tuple[Tuple[Tuple[str, str], ...], Tuple[Tuple[str, str], ...]]:
        defaults: Dict[str, str] = {}
        updates: Dict[str, str] = {}
        for entry in datalayer:
            if isinstance(entry, (list, tuple)) and len(entry) >= 3:
                cmd = str(entry[0]).strip().lower()
                action = str(entry[1]).strip().lower()
                payload = entry[2]
                if cmd == "consent" and isinstance(payload, Mapping):
                    target = defaults if action == "default" else updates if action == "update" else None
                    if target is not None:
                        for k, v in payload.items():
                            kl = str(k).strip().lower()
                            if kl in _CONSENT_V2_KEYS:
                                target[kl] = str(v).strip().lower()
            elif isinstance(entry, Mapping):
                cmd = str(entry.get("0", "")).strip().lower()
                action = str(entry.get("1", "")).strip().lower()
                payload = entry.get("2")
                if cmd == "consent" and isinstance(payload, Mapping):
                    target = defaults if action == "default" else updates if action == "update" else None
                    if target is not None:
                        for k, v in payload.items():
                            kl = str(k).strip().lower()
                            if kl in _CONSENT_V2_KEYS:
                                target[kl] = str(v).strip().lower()
                else:
                    ev_name = str(entry.get("event", "")).strip().lower()
                    if "consent" in ev_name:
                        target = defaults if "default" in ev_name else updates
                        for k, v in entry.items():
                            kl = str(k).strip().lower()
                            if kl in _CONSENT_V2_KEYS:
                                target[kl] = str(v).strip().lower()
        return tuple(sorted(defaults.items())), tuple(sorted(updates.items()))

    @classmethod
    def _is_cookieless_denied_google_ping(
        cls, url: str, default_state: Mapping[str, str]
    ) -> bool:
        parsed = urlparse(str(url or ""))
        host = (parsed.hostname or "").lower()
        path = (parsed.path or "").lower()
        is_google = (
            "google-analytics.com" in host
            or "analytics.google.com" in host
            or path == "/g/collect"
        )
        if not is_google:
            return False
        q = parse_qs(parsed.query, keep_blank_values=False)
        gcs_vals = q.get("gcs", [])
        return "G100" in gcs_vals and default_state.get("ad_storage") == "denied"

    def _build_snapshot(
        self,
        phase: str,
        cookies: Sequence[str],
        beacon_urls: Sequence[str],
        datalayer: Sequence[Any],
    ) -> ConsentPhaseSnapshot:
        unique_cookies = tuple(sorted({str(c).strip() for c in cookies if str(c).strip()}))
        marketing_cookies = tuple(c for c in unique_cookies if self.is_marketing_cookie(c))
        beacons = tuple(
            str(u) for u in beacon_urls if self.is_tracking_beacon_url(str(u))
        )
        gcs_vals, gcd_vals = self.extract_gcs_gcd(beacons)
        defaults, updates = self.extract_datalayer_consent(datalayer)
        return ConsentPhaseSnapshot(
            phase=phase,
            cookies=unique_cookies,
            marketing_cookies=marketing_cookies,
            tracking_beacons=beacons,
            gcs_values=gcs_vals,
            gcd_values=gcd_vals,
            consent_default_state=defaults,
            consent_update_state=updates,
        )

    def audit(
        self,
        *,
        pre_cookies: Sequence[str],
        pre_beacon_urls: Sequence[str],
        pre_datalayer: Sequence[Any] = (),
        post_cookies: Sequence[str] = (),
        post_beacon_urls: Sequence[str] = (),
        post_datalayer: Sequence[Any] = (),
        consent_button_clicked: bool = False,
    ) -> ConsentModeV2AuditReport:
        pre_snap = self._build_snapshot("pre_consent", pre_cookies, pre_beacon_urls, pre_datalayer)
        post_snap = (
            self._build_snapshot("post_consent", post_cookies, post_beacon_urls, post_datalayer)
            if consent_button_clicked or post_cookies or post_beacon_urls or post_datalayer
            else None
        )

        default_map = dict(pre_snap.consent_default_state)
        illegal_cookies = pre_snap.marketing_cookies
        illegal_beacons = tuple(
            u
            for u in pre_snap.tracking_beacons
            if not self._is_cookieless_denied_google_ping(u, default_map)
        )

        consent_v2_detected = bool(
            pre_snap.consent_default_state
            or pre_snap.gcs_values
            or pre_snap.gcd_values
            or (
                post_snap is not None
                and (
                    post_snap.consent_update_state
                    or post_snap.gcs_values
                    or post_snap.gcd_values
                )
            )
        )

        post_activated = False
        if post_snap is not None:
            post_update_map = dict(post_snap.consent_update_state)
            post_activated = bool(
                post_snap.tracking_beacons
                or post_snap.marketing_cookies
                or any(v == "granted" for v in post_update_map.values())
            )

        sgtm_consent_leak = False
        for snap in (pre_snap, post_snap):
            if snap is None:
                continue
            has_denied_gcs = any(g.startswith("G10") for g in snap.gcs_values)
            has_non_google_beacon = any(
                "facebook.com" in u.lower() or "tiktok.com" in u.lower()
                for u in snap.tracking_beacons
            )
            if has_denied_gcs and has_non_google_beacon:
                sgtm_consent_leak = True
                break

        findings: List[str] = []
        if illegal_cookies:
            findings.append(
                f"[CRITICAL] Marketing/tracking cookies set BEFORE user consent: {', '.join(illegal_cookies)}."
            )
        if illegal_beacons:
            findings.append(
                f"[CRITICAL] {len(illegal_beacons)} tracking beacon(s) fired BEFORE user consent."
            )
        if sgtm_consent_leak:
            findings.append(
                "[CRITICAL] sGTM/Consent leak: Meta/TikTok tracking beacon fired while Consent Mode gcs indicates ad_storage denied (G100/G101)."
            )
        if not consent_v2_detected:
            findings.append(
                "[WARN] No Google Consent Mode v2 signals (dataLayer consent default/update or gcs/gcd) detected."
            )
        if consent_button_clicked and not post_activated:
            findings.append(
                "[WARN] Consent banner accepted, but no post-consent tracking beacons or consent update signals fired."
            )

        if illegal_cookies or illegal_beacons or sgtm_consent_leak:
            severity = ConsentAuditSeverity.CRITICAL
            passed = False
        elif not consent_v2_detected or (consent_button_clicked and not post_activated):
            severity = ConsentAuditSeverity.WARN
            passed = False
        else:
            severity = ConsentAuditSeverity.PASS
            passed = True
            findings.append(
                "[PASS] Zero pre-consent tracking leaks; Consent Mode v2 gated cleanly until user acceptance."
            )

        return ConsentModeV2AuditReport(
            pre_consent=pre_snap,
            post_consent=post_snap,
            consent_button_clicked=bool(consent_button_clicked),
            consent_mode_v2_detected=consent_v2_detected,
            pre_consent_illegal_cookies=illegal_cookies,
            pre_consent_illegal_beacons=illegal_beacons,
            post_consent_tracking_activated=post_activated,
            severity=severity,
            findings=tuple(findings),
            passed=passed,
        )
