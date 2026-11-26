"""Deterministic zero-mock unit tests for Cortexa Ads Auditor (Meta Pixel/CAPI + Google Ads Enhanced Conversions)."""
from __future__ import annotations

from decimal import Decimal
import hashlib
from pathlib import Path

from cortexa.brain.ads_auditor import (
    AdsAuditor,
    AdsTelemetryIngestor,
    GoogleAdsEnhancedAuditor,
    MetaCapiDeduplicationAuditor,
    TelemetryPayloadGate,
    parse_decimal_amount,
)
from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.contracts.models import (
    CapiEvent,
    MonetaryAmount,
    NavigationStep,
    QuarantineReason,
    TelemetryKind,
)

# Authentic 43-byte 1x1 transparent GIF returned by real Meta/Google ad beacons
_GIF_1X1_BYTES = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00!"
    b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)


def _sha256_norm(value: str) -> str:
    return hashlib.sha256(value.strip().lower().encode("utf-8")).hexdigest()


def test_beacons_bypass_quarantine_while_malformed_capi_json_and_soft_block_quarantine() -> None:
    ingestor = AdsTelemetryIngestor()

    meta_step = NavigationStep(
        step_index=1,
        url="https://www.facebook.com/tr?id=123456&ev=Purchase&eid=evt-101&cd[currency]=USD",
        ts=1_700_000_001.0,
        status_code=204,
        content_type="text/plain",
    )
    ga4_step = NavigationStep(
        step_index=2,
        url="https://analytics.google.com/g/collect?v=2&tid=G-TEST123&en=purchase",
        ts=1_700_000_002.0,
        status_code=200,
        content_type="image/gif",
    )
    gads_step = NavigationStep(
        step_index=3,
        url="https://www.googleadservices.com/pagead/conversion/987654/?gclid=EAIaIQobChMI",
        ts=1_700_000_003.0,
        status_code=200,
        content_type="image/gif",
    )
    bad_capi_step = NavigationStep(
        step_index=4,
        url="https://graph.facebook.com/v20.0/123456/events",
        ts=1_700_000_004.0,
        status_code=200,
        content_type="application/json",
    )
    waf_html_step = NavigationStep(
        step_index=5,
        url="https://shop.example.com/checkout",
        ts=1_700_000_005.0,
        status_code=200,
        content_type="text/html",
    )

    rec_meta = ingestor.ingest(step=meta_step, status_code=204, content_type="text/plain", body=b"")
    rec_ga4 = ingestor.ingest(step=ga4_step, status_code=200, content_type="image/gif", body=_GIF_1X1_BYTES)
    rec_gads = ingestor.ingest(step=gads_step, status_code=200, content_type="image/gif", body=_GIF_1X1_BYTES)
    rec_bad_capi = ingestor.ingest(
        step=bad_capi_step,
        status_code=200,
        content_type="application/json",
        body='{"events_received": broken',
    )
    rec_waf = ingestor.ingest(
        step=waf_html_step,
        status_code=200,
        content_type="text/html",
        body="<html><body><h1>Just a moment...</h1><p>Verify you are a human</p></body></html>",
    )

    assert rec_meta is not None
    assert rec_meta.kind == TelemetryKind.BEACON
    assert rec_meta.quarantined is False
    assert rec_meta.quarantine_reason == QuarantineReason.NONE
    assert rec_meta.payload["eid"] == "evt-101"

    assert rec_ga4 is not None
    assert rec_ga4.kind == TelemetryKind.BEACON
    assert rec_ga4.quarantined is False
    assert rec_ga4.quarantine_reason == QuarantineReason.NONE
    assert rec_ga4.payload["en"] == "purchase"

    assert rec_gads is not None
    assert rec_gads.kind == TelemetryKind.BEACON
    assert rec_gads.quarantined is False
    assert rec_gads.payload["gclid"] == "EAIaIQobChMI"

    assert rec_bad_capi is not None
    assert rec_bad_capi.kind == TelemetryKind.CAPI_JSON
    assert rec_bad_capi.quarantined is True
    assert rec_bad_capi.quarantine_reason == QuarantineReason.NON_HTML_OR_UNPARSABLE_JSON

    assert rec_waf is not None
    assert rec_waf.kind == TelemetryKind.HTML_DOCUMENT
    assert rec_waf.quarantined is True
    assert rec_waf.quarantine_reason == QuarantineReason.SOFT_BLOCK_DETECTED


def test_ingestor_enforces_max_body_bytes_max_events_and_skips_heavy_assets() -> None:
    ingestor = AdsTelemetryIngestor(max_body_bytes=65_536, max_events=2_000)

    # Heavy image/font assets must be pre-filtered before ingestion
    asset_step = NavigationStep(step_index=0, url="https://cdn.example.com/hero.png", ts=1_700_000_000.0)
    assert ingestor.ingest(step=asset_step, status_code=200, content_type="image/png", body=b"\x89PNG" * 1000) is None
    assert len(ingestor.records) == 0

    # Oversized HTML body exceeding 65_536 bytes must be truncated cleanly
    oversized_html = "<html><body>" + ("x" * 70_000) + "fbq('track', 'PageView');</body></html>"
    html_step = NavigationStep(step_index=1, url="https://shop.example.com/product", ts=1_700_000_001.0)
    rec_big = ingestor.ingest(step=html_step, status_code=200, content_type="text/html", body=oversized_html)
    assert rec_big is not None
    assert rec_big.truncated is True
    assert ingestor.truncated_records_count == 1

    # Push 2,499 more beacon events -> total attempts 2,500; cap at 2,000, drop 500
    for idx in range(2_499):
        step = NavigationStep(
            step_index=2 + idx,
            url=f"https://www.facebook.com/tr?id=123&ev=ViewContent&eid=e-{idx}",
            ts=1_700_000_010.0 + idx,
        )
        ingestor.ingest(step=step, status_code=204, content_type="text/plain", body=b"")

    assert len(ingestor.records) == 2_000
    assert ingestor.dropped_events_count == 500


def test_decimal_precision_avoids_float_drift_and_catches_currency_parity_mismatch() -> None:
    val_a, err_a = parse_decimal_amount(0.1)
    val_b, err_b = parse_decimal_amount(0.2)
    val_bool, err_bool = parse_decimal_amount(True)

    assert err_a is None and err_b is None
    assert val_a is not None and val_b is not None
    assert val_a + val_b == Decimal("0.3")
    assert val_bool is None and err_bool == "BOOLEAN_NOT_ALLOWED_AS_AMOUNT"

    gate = TelemetryPayloadGate()
    ok, reason, _, amt = gate.evaluate_payload(
        kind=TelemetryKind.BEACON,
        url="https://www.facebook.com/tr?id=123&ev=Purchase",
        status_code=204,
        content_type="text/plain",
        body=b"",
        raw_value=19.99,
        raw_currency="  usd ",
    )
    assert ok is True
    assert reason == QuarantineReason.NONE
    assert amt == MonetaryAmount(value=Decimal("19.99"), currency="USD")

    # Missing currency with value present -> CURRENCY_PARITY_MISMATCH
    ok_missing, reason_missing, _, amt_missing = gate.evaluate_payload(
        kind=TelemetryKind.BEACON,
        url="https://www.facebook.com/tr?id=123&ev=Purchase",
        status_code=204,
        content_type="text/plain",
        body=b"",
        raw_value=49.99,
        raw_currency=None,
    )
    assert ok_missing is False
    assert reason_missing == QuarantineReason.CURRENCY_PARITY_MISMATCH
    assert amt_missing is None

    # Invalid ISO-4217 currency code -> CURRENCY_PARITY_MISMATCH
    ok_bad_cur, reason_bad_cur, _, _ = gate.evaluate_payload(
        kind=TelemetryKind.BEACON,
        url="https://www.facebook.com/tr?id=123&ev=Purchase",
        status_code=204,
        content_type="text/plain",
        body=b"",
        raw_value="25.00",
        raw_currency="USDD",
    )
    assert ok_bad_cur is False
    assert reason_bad_cur == QuarantineReason.CURRENCY_PARITY_MISMATCH


def test_meta_capi_deduplicator_detects_duplicates_missing_ids_pixel_parity_and_skew() -> None:
    now_ts = 1_700_000_000.0
    auditor = MetaCapiDeduplicationAuditor(window_seconds=86_400.0, max_clock_skew_seconds=300.0)

    capi_events = [
        CapiEvent(
            event_name="Purchase",
            event_time=now_ts - 10.0,
            event_id="ord-1",
            amount=MonetaryAmount(value=Decimal("19.99"), currency="USD"),
        ),
        # Exact duplicate within window with mismatched currency
        CapiEvent(
            event_name="Purchase",
            event_time=now_ts - 5.0,
            event_id="ord-1",
            amount=MonetaryAmount(value=Decimal("19.99"), currency="EUR"),
        ),
        # Missing event_id
        CapiEvent(
            event_name="Purchase",
            event_time=now_ts - 2.0,
            event_id=None,
            amount=MonetaryAmount(value=Decimal("10.01"), currency="USD"),
        ),
        # Server-only event (unmatched on pixel)
        CapiEvent(
            event_name="Purchase",
            event_time=now_ts - 1.0,
            event_id="ord-server-only",
            amount=MonetaryAmount(value=Decimal("50.00"), currency="BDT"),
        ),
    ]
    pixel_events = [
        # Skewed by 600s (> 300s threshold) relative to CAPI ord-1
        CapiEvent(
            event_name="Purchase",
            event_time=now_ts - 610.0,
            event_id="ord-1",
            amount=MonetaryAmount(value=Decimal("19.99"), currency="USD"),
        ),
        CapiEvent(
            event_name="Purchase",
            event_time=now_ts - 3.0,
            event_id="ord-pixel-only",
            amount=MonetaryAmount(value=Decimal("5.00"), currency="USD"),
        ),
    ]

    report = auditor.audit(capi_events, pixel_events=pixel_events, now_ts=now_ts)
    assert report.total_events == 4
    assert report.unique_events == 3
    assert report.duplicate_event_ids == ("ord-1",)
    assert report.missing_event_id_count == 1
    assert report.currency_mismatches == ("ord-1",)
    assert report.totals_by_currency == {"USD": Decimal("30.00"), "BDT": Decimal("50.00")}
    assert report.matched_pixel_capi_ids == ("ord-1",)
    assert report.unmatched_pixel_ids == ("ord-pixel-only",)
    assert report.unmatched_capi_ids == ("ord-server-only",)
    assert report.skewed_event_ids == ("ord-1",)


def test_google_ads_enhanced_auditor_gclid_persistence_and_pii_leak_detection() -> None:
    auditor = GoogleAdsEnhancedAuditor()
    steps = [
        NavigationStep(
            step_index=1,
            url="https://shop.example.com/?gclid=GCLID_999&wbraid=WBRAID_777",
            ts=1_700_000_000.0,
        ),
        NavigationStep(
            step_index=2,
            url="https://shop.example.com/cart",
            ts=1_700_000_020.0,
            cookies=(("_gcl_aw", "GCL.1700000000.GCLID_999"),),
        ),
        NavigationStep(
            step_index=3,
            url="https://shop.example.com/thank-you",
            ts=1_700_000_040.0,
            cookies=(("_gcl_aw", "GCL.1700000000.GCLID_999"),),
        ),
    ]

    valid_email_hash = _sha256_norm("buyer@example.com")
    report = auditor.audit(
        steps,
        user_data_samples=[
            {"em": valid_email_hash, "ph": "+14155552671"},
            {"sha256_email_address": "NOT_A_VALID_SHA256_HASH"},
        ],
    )
    assert dict(report.initial_click_ids) == {"gclid": "GCLID_999", "wbraid": "WBRAID_777"}
    assert "gclid" in dict(report.persisted_click_ids)
    assert report.lost_click_ids == ("wbraid",)
    assert report.valid_sha256_fields == ("em",)
    assert report.unhashed_pii_leaks == ("ph",)
    assert report.invalid_sha256_fields == ("sha256_email_address",)
    assert report.passed is False

    # Clean case: gclid persisted + properly normalized SHA-256 hashes only
    clean_steps = [
        NavigationStep(step_index=1, url="https://shop.example.com/?gclid=CLEAN_1", ts=1_700_000_000.0),
        NavigationStep(
            step_index=2,
            url="https://shop.example.com/thank-you",
            ts=1_700_000_030.0,
            storage=(("gclid", "CLEAN_1"),),
        ),
    ]
    clean_report = auditor.audit(
        clean_steps,
        user_data_samples=[{"em": valid_email_hash, "ph": _sha256_norm("+14155552671")}],
    )
    assert clean_report.lost_click_ids == ()
    assert clean_report.unhashed_pii_leaks == ()
    assert clean_report.invalid_sha256_fields == ()
    assert clean_report.passed is True


def test_end_to_end_ads_auditor_uses_injected_now_ts_and_ordered_steps() -> None:
    fixed_now = 1_700_000_000.0
    step_checkout = NavigationStep(
        step_index=2,
        url="https://shop.example.com/checkout",
        ts=fixed_now - 5.0,
        cookies=(("_gcl_aw", "GCL.1700000000.G123"),),
    )
    step_landing = NavigationStep(
        step_index=1,
        url="https://shop.example.com/?gclid=G123",
        ts=fixed_now - 30.0,
    )
    beacon_step = NavigationStep(
        step_index=2,
        url="https://www.facebook.com/tr?id=111&ev=Purchase&eid=evt-final",
        ts=fixed_now - 4.0,
    )

    auditor = AdsAuditor()
    summary = auditor.run_audit(
        steps=[step_checkout, step_landing],
        raw_events=[
            (beacon_step, 204, "text/plain", b"", Decimal("99.95"), "USD"),
            (step_checkout, 200, "text/html", "<html><body><h1>Thank you</h1><script>fbq('track','Purchase');</script></body></html>", None, None),
        ],
        capi_events=[
            CapiEvent(
                event_name="Purchase",
                event_time=fixed_now - 3.0,
                event_id="evt-final",
                amount=MonetaryAmount(value=Decimal("99.95"), currency="USD"),
            )
        ],
        pixel_events=[
            CapiEvent(
                event_name="Purchase",
                event_time=fixed_now - 4.0,
                event_id="evt-final",
                amount=MonetaryAmount(value=Decimal("99.95"), currency="USD"),
            )
        ],
        enhanced_user_data=[{"em": _sha256_norm("client@example.com")}],
        now_ts=fixed_now,
    )

    assert summary.audited_at_ts == fixed_now
    assert [s.step_index for s in summary.steps] == [1, 2]
    assert len(summary.accepted_records) == 2
    assert len(summary.quarantined_records) == 0
    assert summary.dropped_events_count == 0
    assert summary.deduplication.matched_pixel_capi_ids == ("evt-final",)
    assert summary.deduplication.totals_by_currency == {"USD": Decimal("99.95")}
    assert summary.google_ads.passed is True


def test_arch_gate_l0_purity_and_zero_mock_compliance() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    gate = ArchitectureAndAntiGamingGate(repo_root / "src" / "cortexa")
    dir_report = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)
    relevant = [
        v
        for v in dir_report.violations
        if v.file_path in ("contracts/models.py", "brain/ads_auditor.py", "brain/__init__.py")
    ]
    assert relevant == [], f"Unexpected arch_gate violations: {relevant}"

    test_src = Path(__file__).read_text(encoding="utf-8")
    test_violations = gate.audit_source_text(
        test_src,
        virtual_rel_path="tests/unit/test_ads_auditor.py",
        check_mock=True,
        check_stubs=True,
    )
    assert test_violations == [], f"Test file arch_gate violations: {test_violations}"
