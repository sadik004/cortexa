"""Real integration tests for HybridAuthSessionManager (zero mocks, real local HTTP portal).

Verifies:
1. `.gitignore` enforcement + secret redaction + LLM prompt secret injection guard.
2. Layer 1: API Token priority (bypasses browser completely, zero raw token exposure).
3. Layer 3 -> Layer 2: Real `.env` auto-login on standard HTTP form followed by Saved Session reuse.
4. Layer 4: Graceful pause (strictly zero bypass) on 2FA/OTP and CAPTCHA challenges.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from urllib.parse import parse_qs

import pytest

from cortexa.contracts.exceptions import CortexaError
from cortexa.contracts.models import (
    AuthChallengeType,
    AuthResolutionLayer,
    AuthServiceProfile,
)
from cortexa.session.hybrid_auth_manager import (
    REDACTED_PLACEHOLDER,
    DotEnvCredentialVault,
    HybridAuthSessionManager,
    verify_dotenv_gitignored,
)

_TEST_EMAIL = "ops@cortexa.test"
_TEST_PASSWORD = "SuperSecretPortalPass!2026"
_TEST_API_TOKEN = "EAAB_CORTEXA_LIVE_TOKEN_99887766"
_SESSION_COOKIE = "cortexa_sess=valid_session_xyz"


class _LocalAuthPortalHandler(BaseHTTPRequestHandler):
    """Real local HTTP server simulating standard login, saved cookie, 2FA, and CAPTCHA."""

    def log_message(self, format: str, *args: object) -> None:
        return

    def _has_valid_session(self) -> bool:
        cookie_hdr = self.headers.get("Cookie", "")
        return _SESSION_COOKIE in cookie_hdr

    def _send_html(self, status: int, body: str, extra_headers: dict[str, str] | None = None) -> None:
        encoded = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self) -> None:
        if self.path == "/login":
            if self._has_valid_session():
                self.send_response(302)
                self.send_header("Location", "/dashboard")
                self.end_headers()
                return
            self._send_html(
                200,
                """<!doctype html><html><body>
                <h1>Portal Sign In</h1>
                <form method="POST" action="/login">
                  <input type="email" name="email" />
                  <input type="password" name="password" />
                  <button type="submit">Sign In</button>
                </form>
                </body></html>""",
            )
            return

        if self.path == "/dashboard":
            if not self._has_valid_session():
                self.send_response(302)
                self.send_header("Location", "/login")
                self.end_headers()
                return
            self._send_html(
                200,
                """<!doctype html><html><body>
                <main data-testid="dashboard-ready">Welcome to Cortexa Portal Dashboard</main>
                </body></html>""",
            )
            return

        if self.path == "/login-2fa":
            self._send_html(
                200,
                """<!doctype html><html><body>
                <h1>2FA Portal Sign In</h1>
                <form method="POST" action="/login-2fa">
                  <input type="email" name="email" />
                  <input type="password" name="password" />
                  <button type="submit">Continue</button>
                </form>
                </body></html>""",
            )
            return

        if self.path == "/verify-2fa":
            self._send_html(
                200,
                """<!doctype html><html><body>
                <h1>Two-Factor Authentication (2FA)</h1>
                <p>Please enter the 6-digit One-Time Passcode from your authenticator app.</p>
                <form method="POST" action="/verify-2fa">
                  <input type="text" autocomplete="one-time-code" name="otp" />
                  <button type="submit">Verify</button>
                </form>
                </body></html>""",
            )
            return

        if self.path == "/login-captcha":
            self._send_html(
                200,
                """<!doctype html><html><body>
                <h1>Verify you are human</h1>
                <div class="cf-turnstile" data-sitekey="local-test"></div>
                <form method="POST" action="/login-captcha">
                  <input type="email" name="email" />
                  <input type="password" name="password" />
                  <button type="submit">Sign In</button>
                </form>
                </body></html>""",
            )
            return

        self._send_html(404, "<h1>Not Found</h1>")

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw_body = self.rfile.read(length).decode("utf-8", errors="replace")
        fields = parse_qs(raw_body)
        email = (fields.get("email") or [""])[0]
        password = (fields.get("password") or [""])[0]

        if self.path == "/login":
            if email == _TEST_EMAIL and password == _TEST_PASSWORD:
                self.send_response(302)
                self.send_header("Set-Cookie", f"{_SESSION_COOKIE}; Path=/; HttpOnly")
                self.send_header("Location", "/dashboard")
                self.end_headers()
                return
            self._send_html(401, "<h1>Invalid email or password</h1>")
            return

        if self.path == "/login-2fa":
            if email == _TEST_EMAIL and password == _TEST_PASSWORD:
                self.send_response(302)
                self.send_header("Location", "/verify-2fa")
                self.end_headers()
                return
            self._send_html(401, "<h1>Invalid credentials</h1>")
            return

        self._send_html(404, "<h1>Not Found</h1>")


@pytest.fixture(scope="module")
def local_auth_portal() -> str:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _LocalAuthPortalHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()


def test_gitignore_and_vault_security_invariants(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    assert verify_dotenv_gitignored(repo_root) is True

    # Repo without .env in .gitignore must be rejected when enforce_gitignore=True
    unsafe_repo = tmp_path / "unsafe_repo"
    unsafe_repo.mkdir()
    (unsafe_repo / ".gitignore").write_text("*.pyc\n", encoding="utf-8")
    dotenv_file = unsafe_repo / ".env"
    dotenv_file.write_text(f"PORTAL_PASS={_TEST_PASSWORD}\n", encoding="utf-8")

    with pytest.raises(CortexaError, match="Security violation"):
        DotEnvCredentialVault(
            dotenv_path=dotenv_file,
            repo_root=unsafe_repo,
            environ={},
            enforce_gitignore=True,
        )

    # Safe repo with .env ignored
    (unsafe_repo / ".gitignore").write_text("*.pyc\n.env\n", encoding="utf-8")
    vault = DotEnvCredentialVault(
        dotenv_path=dotenv_file,
        repo_root=unsafe_repo,
        environ={"META_SYSTEM_USER_TOKEN": _TEST_API_TOKEN},
        enforce_gitignore=True,
    )

    assert _TEST_PASSWORD not in repr(vault)
    assert _TEST_API_TOKEN not in repr(vault)

    dirty_log = f"Login failed with {_TEST_PASSWORD} and Authorization: Bearer {_TEST_API_TOKEN}"
    cleaned = vault.sanitize_text(dirty_log)
    assert _TEST_PASSWORD not in cleaned
    assert _TEST_API_TOKEN not in cleaned
    assert REDACTED_PLACEHOLDER in cleaned

    with pytest.raises(CortexaError, match="LLM prompt"):
        vault.assert_no_secrets_in_prompt(f"Please log in using {_TEST_PASSWORD}")

    with pytest.raises(CortexaError, match="LLM prompt"):
        vault.assert_no_secrets_in_prompt(f"Use token {_TEST_API_TOKEN} to call Graph API")

    # Clean prompt without secrets must pass
    vault.assert_no_secrets_in_prompt("Audit Meta Pixel deduplication and EMQ score.")


def test_layer1_api_token_priority_skips_browser(tmp_path: Path) -> None:
    safe_repo = tmp_path / "safe_repo"
    safe_repo.mkdir()
    (safe_repo / ".gitignore").write_text(".env\n", encoding="utf-8")
    dotenv_file = safe_repo / ".env"
    dotenv_file.write_text(f"META_SYSTEM_USER_TOKEN={_TEST_API_TOKEN}\n", encoding="utf-8")

    vault = DotEnvCredentialVault(
        dotenv_path=dotenv_file,
        repo_root=safe_repo,
        environ={},
        enforce_gitignore=True,
    )
    mgr = HybridAuthSessionManager(vault)
    profile = AuthServiceProfile(
        service_name="meta_ads",
        login_url="https://business.facebook.com/login",
        api_token_env_vars=("META_SYSTEM_USER_TOKEN",),
        username_env_var="META_EMAIL",
        password_env_var="META_PASSWORD",
    )

    res = mgr.resolve_auth(profile)
    assert res.authenticated is True
    assert res.layer_used == AuthResolutionLayer.API_TOKEN
    assert res.token_env_var == "META_SYSTEM_USER_TOKEN"
    assert res.token_fingerprint is not None and len(res.token_fingerprint) == 8
    assert res.requires_human_action is False

    serialized = json.dumps(res.to_dict())
    assert _TEST_API_TOKEN not in serialized


def test_layers_2_3_4_real_local_http_portal_and_2fa_captcha_pause(
    local_auth_portal: str, tmp_path: Path
) -> None:
    from playwright.sync_api import sync_playwright

    safe_repo = tmp_path / "portal_repo"
    safe_repo.mkdir()
    (safe_repo / ".gitignore").write_text(".env\n", encoding="utf-8")
    dotenv_file = safe_repo / ".env"
    dotenv_file.write_text(
        f"PORTAL_EMAIL={_TEST_EMAIL}\nPORTAL_PASSWORD={_TEST_PASSWORD}\n",
        encoding="utf-8",
    )

    vault = DotEnvCredentialVault(
        dotenv_path=dotenv_file,
        repo_root=safe_repo,
        environ={},
        enforce_gitignore=True,
    )
    mgr = HybridAuthSessionManager(vault)

    std_profile = AuthServiceProfile(
        service_name="local_standard_portal",
        login_url=f"{local_auth_portal}/login",
        username_env_var="PORTAL_EMAIL",
        password_env_var="PORTAL_PASSWORD",
        authenticated_url_markers=("/dashboard",),
        authenticated_selectors=("[data-testid='dashboard-ready']",),
    )
    twofa_profile = AuthServiceProfile(
        service_name="local_2fa_portal",
        login_url=f"{local_auth_portal}/login-2fa",
        username_env_var="PORTAL_EMAIL",
        password_env_var="PORTAL_PASSWORD",
        authenticated_url_markers=("/dashboard",),
    )
    captcha_profile = AuthServiceProfile(
        service_name="local_captcha_portal",
        login_url=f"{local_auth_portal}/login-captcha",
        username_env_var="PORTAL_EMAIL",
        password_env_var="PORTAL_PASSWORD",
        authenticated_url_markers=("/dashboard",),
    )

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()
        try:
            # Layer 3: Standard form auto-login using .env
            res_login = mgr.resolve_auth(std_profile, page=page)
            assert res_login.authenticated is True
            assert res_login.layer_used == AuthResolutionLayer.ENV_FORM_LOGIN
            assert res_login.challenge_type == AuthChallengeType.NONE
            assert res_login.requires_human_action is False
            assert "/dashboard" in res_login.current_url
            assert _TEST_PASSWORD not in json.dumps(res_login.to_dict())

            # Layer 2: Saved session reuse (cookie persists in context)
            res_saved = mgr.resolve_auth(std_profile, page=page)
            assert res_saved.authenticated is True
            assert res_saved.layer_used == AuthResolutionLayer.SAVED_BROWSER_SESSION
            assert res_saved.requires_human_action is False

            # Layer 4a: 2FA / OTP graceful pause (strictly zero bypass)
            res_2fa = mgr.resolve_auth(twofa_profile, page=page)
            assert res_2fa.authenticated is False
            assert res_2fa.layer_used == AuthResolutionLayer.HUMAN_INTERVENTION_REQUIRED
            assert res_2fa.challenge_type == AuthChallengeType.TWO_FACTOR_OTP
            assert res_2fa.requires_human_action is True
            assert _TEST_PASSWORD not in json.dumps(res_2fa.to_dict())

            # Layer 4b: CAPTCHA graceful pause before submission (strictly zero bypass)
            res_captcha = mgr.resolve_auth(captcha_profile, page=page)
            assert res_captcha.authenticated is False
            assert res_captcha.layer_used == AuthResolutionLayer.HUMAN_INTERVENTION_REQUIRED
            assert res_captcha.challenge_type == AuthChallengeType.CAPTCHA
            assert res_captcha.requires_human_action is True
        finally:
            context.close()
            browser.close()
