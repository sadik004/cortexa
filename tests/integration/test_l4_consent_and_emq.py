"""Real local HTTP fixture integration tests for L4_CONSENT_AND_EMQ (zero mocks).

Verifies:
1. GDPR Consent Mode v2 Pre/Post Audit:
   - Illegal pre-consent `_fbp`/`_ga` cookies + `/tr` pixel firing flagged as `CRITICAL`.
   - Clean Consent Mode v2 gating (`consent default denied` -> click accept -> `consent update granted` + `gcs=G111`) flagged as `PASS`.
2. Weighted Meta EMQ (0.0-10.0) Scorer in Decimal:
   - Low EMQ (< 6.0) -> `FAIL`, Medium (6.0-7.9) -> `WARN`, High (8.0+) -> `PASS`.
   - Plaintext email/phone PII strictly rejected (`0.0` credit, flagged in `unhashed_pii_fields`).
"""
from __future__ import annotations

from decimal import Decimal
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

import pytest

from cortexa.brain.ads_auditor import AdsAuditor, GdprConsentModeV2Auditor, MetaEmqScorer
from cortexa.brain.live_funnel_auditor import LiveFunnelAuditor
from cortexa.contracts.models import ConsentAuditSeverity, EmqGrade

_GIF_1X1 = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,"
    b"\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)


def _sha256(val: str) -> str:
    return hashlib.sha256(val.strip().lower().encode("utf-8")).hexdigest()


class _ConsentStorefrontHandler(BaseHTTPRequestHandler):
    """Real local HTTP storefront simulating illegal pre-consent tracking vs clean Consent Mode v2."""

    def log_message(self, format: str, *args: object) -> None:
        return

    def _send_html(self, body: str) -> None:
        encoded = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self) -> None:
        if self.path.startswith("/tr") or self.path.startswith("/g/collect"):
            self.send_response(200)
            self.send_header("Content-Type", "image/gif")
            self.send_header("Content-Length", str(len(_GIF_1X1)))
            self.end_headers()
            self.wfile.write(_GIF_1X1)
            return

        if self.path == "/illegal-preconsent":
            self._send_html(
                """<!doctype html><html><body>
                <h1>Leaky Storefront</h1>
                <button data-testid="accept-consent">Accept All Cookies</button>
                <script>
                  window.dataLayer = window.dataLayer || [];
                  // Illegal: drops marketing cookies and fires Meta Pixel BEFORE consent!
                  document.cookie = "_fbp=fb.1.1700000000.123456789; path=/";
                  document.cookie = "_ga=GA1.1.987654321.1700000000; path=/";
                  fetch("/tr?id=111222333444&ev=PageView");
                </script>
                </body></html>"""
            )
            return

        if self.path == "/clean-consent-v2":
            self._send_html(
                """<!doctype html><html><body>
                <h1>GDPR Consent Mode v2 Storefront</h1>
                <button data-testid="accept-consent" id="accept-btn">Accept All Cookies</button>
                <script>
                  window.dataLayer = window.dataLayer || [];
                  // Step 1: Deny all consent storage by default; zero marketing cookies/beacons pre-consent
                  window.dataLayer.push(["consent", "default", {
                    ad_storage: "denied",
                    analytics_storage: "denied",
                    ad_user_data: "denied",
                    ad_personalization: "denied"
                  }]);
                  document.getElementById("accept-btn").addEventListener("click", function() {
                    window.dataLayer.push(["consent", "update", {
                      ad_storage: "granted",
                      analytics_storage: "granted",
                      ad_user_data: "granted",
                      ad_personalization: "granted"
                    }]);
                    document.cookie = "_fbp=fb.1.1700000000.999888777; path=/";
                    document.cookie = "_ga=GA1.1.123123123.1700000000; path=/";
                    Promise.all([
                      fetch("/tr?id=999888777666&ev=PageView"),
                      fetch("/g/collect?v=2&tid=G-CORTEXA123&gcs=G111&gcd=13r3r3r3r5")
                    ]).then(function() {
                      var marker = document.createElement("div");
                      marker.setAttribute("data-testid", "consent-tracking-live");
                      document.body.appendChild(marker);
                    });
                  });
                </script>
                </body></html>"""
            )
            return

        self.send_response(404)
        self.end_headers()


@pytest.fixture(scope="module")
def local_consent_storefront() -> str:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ConsentStorefrontHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()


def test_live_illegal_pre_consent_flags_critical(local_consent_storefront: str) -> None:
    auditor = LiveFunnelAuditor(headless=True, timeout_ms=10_000.0)
    report = auditor.audit_consent_pre_post(
        f"{local_consent_storefront}/illegal-preconsent",
        consent_accept_selector="[data-testid='accept-consent']",
    )

    assert report.severity == ConsentAuditSeverity.CRITICAL
    assert report.passed is False
    assert "_fbp" in report.pre_consent_illegal_cookies
    assert "_ga" in report.pre_consent_illegal_cookies
    assert any("/tr" in u for u in report.pre_consent_illegal_beacons)
    assert any("CRITICAL" in f for f in report.findings)


def test_live_clean_consent_mode_v2_gating_passes(local_consent_storefront: str) -> None:
    auditor = LiveFunnelAuditor(headless=True, timeout_ms=10_000.0)
    report = auditor.audit_consent_pre_post(
        f"{local_consent_storefront}/clean-consent-v2",
        consent_accept_selector="[data-testid='accept-consent']",
        post_consent_wait_selector="[data-testid='consent-tracking-live']",
    )

    assert report.severity == ConsentAuditSeverity.PASS
    assert report.passed is True
    assert report.consent_button_clicked is True
    assert report.consent_mode_v2_detected is True
    assert report.pre_consent_illegal_cookies == ()
    assert report.pre_consent_illegal_beacons == ()
    assert dict(report.pre_consent.consent_default_state).get("ad_storage") == "denied"
    assert report.post_consent is not None
    assert dict(report.post_consent.consent_update_state).get("ad_storage") == "granted"
    assert "G111" in report.post_consent.gcs_values
    assert "_fbp" in report.post_consent.marketing_cookies
    assert report.post_consent_tracking_activated is True


def test_meta_emq_weighted_decimal_scoring_tiers_and_pii_rejection() -> None:
    scorer = MetaEmqScorer()
    facade = AdsAuditor()

    # 1. Low EMQ (< 6.0) -> FAIL
    low = scorer.score(
        {
            "fbp": "fb.1.1700000000.123456",
            "client_user_agent": "Mozilla/5.0",
        },
        event_name="Purchase",
    )
    assert low.score == Decimal("1.6")
    assert low.grade == EmqGrade.FAIL
    assert "em" in low.missing_high_impact_parameters
    assert "ph" in low.missing_high_impact_parameters

    # 2. Medium EMQ (6.0-7.9) -> WARN
    medium = scorer.score(
        {
            "em": _sha256("buyer@example.com"),
            "ph": _sha256("+15551234567"),
            "fbp": "fb.1.1700000000.123456",
            "client_ip_address": "203.0.113.10",
            "client_user_agent": "Mozilla/5.0",
        },
        event_name="Lead",
    )
    assert medium.score == Decimal("6.5")
    assert medium.grade == EmqGrade.WARN

    # 3. High EMQ (8.0+ / 10.0 max) -> PASS via AdsAuditor facade
    high = facade.score_meta_emq(
        {
            "em": _sha256("vip@example.com"),
            "ph": _sha256("+15559876543"),
            "fbc": "fb.1.1700000000.IwAR_TEST_CLICK",
            "fbp": "fb.1.1700000000.123456",
            "external_id": _sha256("crm_user_42"),
            "fn": _sha256("ada"),
            "ln": _sha256("lovelace"),
            "zp": _sha256("10001"),
            "client_ip_address": "203.0.113.42",
            "client_user_agent": "Mozilla/5.0",
        },
        event_name="Purchase",
    )
    assert high.score == Decimal("10.0")
    assert high.grade == EmqGrade.PASS
    assert high.missing_high_impact_parameters == ()
    assert high.unhashed_pii_fields == ()

    # 4. Unhashed plaintext email/phone must get 0.0 credit and be flagged
    leaked = scorer.score(
        {
            "em": "raw-buyer@example.com",
            "ph": "+15551234567",
            "fbp": "fb.1.1700000000.123456",
        },
        event_name="Purchase",
    )
    assert leaked.score == Decimal("1.2")
    assert leaked.grade == EmqGrade.FAIL
    assert "em" in leaked.unhashed_pii_fields
    assert "ph" in leaked.unhashed_pii_fields


def test_cookieless_google_consent_mode_v2_ping_not_flagged_critical() -> None:
    report = GdprConsentModeV2Auditor().audit(
        pre_cookies=["session_id"],
        pre_beacon_urls=["https://www.google-analytics.com/g/collect?v=2&gcs=G100&gcd=13p3p3p3p5"],
        pre_datalayer=[
            ["consent", "default", {"ad_storage": "denied", "analytics_storage": "denied"}]
        ],
        post_cookies=["session_id", "_ga"],
        post_beacon_urls=["https://www.google-analytics.com/g/collect?v=2&gcs=G111"],
        post_datalayer=[
            ["consent", "update", {"ad_storage": "granted", "analytics_storage": "granted"}]
        ],
        consent_button_clicked=True,
    )
    assert report.severity == ConsentAuditSeverity.PASS
    assert report.passed is True
    assert report.pre_consent_illegal_beacons == ()


def test_meta_sendbeacon_post_formdata_and_unhashed_protection() -> None:
    """Verify POST sendBeacon FormData/URL-encoded /tr parsing and EMQ rejection of hashed fbp/fbc/ip."""
    from cortexa.brain.ads_auditor import _extract_beacon_payload

    boundary = "----CortexaFormBoundary7MA4YWxkTrZu0gW"
    multipart_body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="id"\r\n\r\n999888777666\r\n'
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="ev"\r\n\r\nPurchase\r\n'
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="eid"\r\n\r\npur_order_10492\r\n'
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="cd[value]"\r\n\r\n149.99\r\n'
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="cd[currency]"\r\n\r\nUSD\r\n'
        f"--{boundary}--\r\n"
    )
    parsed = _extract_beacon_payload(
        "https://www.facebook.com/tr/",
        "image/gif",
        multipart_body,
    )
    assert parsed["id"] == "999888777666"
    assert parsed["ev"] == "Purchase"
    assert parsed["eid"] == "pur_order_10492"
    assert parsed["cd[value]"] == "149.99"
    assert parsed["cd[currency]"] == "USD"

    # Hashing fbp/fbc/client_ip_address MUST award 0.0 credit and flag CRITICAL
    hashed_unhashable = MetaEmqScorer().score(
        {
            "em": _sha256("buyer@example.com"),
            "ph": _sha256("+15551234567"),
            "fbc": _sha256("fb.1.1700000000.IwAR_TEST"),
            "fbp": _sha256("fb.1.1700000000.123456"),
            "client_ip_address": _sha256("203.0.113.10"),
        },
        event_name="Purchase",
    )
    assert hashed_unhashable.score == Decimal("4.5")  # only em (2.5) + ph (2.0)
    assert hashed_unhashable.grade == EmqGrade.FAIL
    assert "fbc" in hashed_unhashable.invalid_hash_fields
    assert "fbp" in hashed_unhashable.invalid_hash_fields
    assert "client_ip_address" in hashed_unhashable.invalid_hash_fields
    assert any("MUST remain raw/unhashed" in f for f in hashed_unhashable.findings)


def test_sgtm_consent_leak_when_gcs_denied_with_meta_beacon() -> None:
    """Flag CRITICAL when Meta/TikTok fires while Consent Mode gcs indicates ad_storage denied (G100/G101)."""
    report = GdprConsentModeV2Auditor().audit(
        pre_cookies=["session_id"],
        pre_beacon_urls=["https://www.google-analytics.com/g/collect?v=2&gcs=G100"],
        pre_datalayer=[["consent", "default", {"ad_storage": "denied"}]],
        post_cookies=["session_id"],
        post_beacon_urls=[
            "https://www.google-analytics.com/g/collect?v=2&gcs=G101",
            "https://www.facebook.com/tr?id=12345&ev=Purchase&eid=pur_1",
        ],
        consent_button_clicked=True,
    )
    assert report.severity == ConsentAuditSeverity.CRITICAL
    assert report.passed is False
    assert any("sGTM/Consent leak" in f for f in report.findings)
