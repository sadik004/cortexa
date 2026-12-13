"""Hybrid 4-Layer Session & .env Authentication Manager.

Enforces the strict 4-layer authentication waterfall:
1. API Token Priority (.env / environment API tokens bypass browser login entirely).
2. Saved SharedChromeCDPHub Session (reuses persistent browser profile cookies/storage).
3. .env Auto-Login for Standard Forms (fills standard email/password forms via Playwright auto-wait).
4. Graceful Human Pause on 2FA / OTP / CAPTCHA (strictly zero bypass; preserves visible tab).

Hard security invariants:
- Verifies `.env` is gitignored before reading local `.env` secrets.
- Never logs, returns, or serializes raw passwords or API tokens (SHA-256 8-char fingerprint only).
- Provides `assert_no_secrets_in_prompt(...)` to block accidental secret injection into LLM prompts.
- Zero `time.sleep`, zero `wait_for_timeout`, zero mocks, zero silent `except: pass`.
"""
from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
import re
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple
from urllib.parse import quote as _url_quote, urlparse

from cortexa.contracts.exceptions import CortexaError
from cortexa.contracts.models import (
    AuthChallengeType,
    AuthResolutionLayer,
    AuthResolutionResult,
    AuthServiceProfile,
)
from cortexa.session.chrome_cdp_hub import SharedChromeCDPHub, discover_running_hub

_logger = logging.getLogger(__name__)

REDACTED_PLACEHOLDER = "[REDACTED_SECRET]"

_BEARER_BASIC_RE = re.compile(
    r"(?i)(\b(?:bearer|basic)\s+)([^\s,;\"']+)"
)

_SENSITIVE_ASSIGNMENT_RE = re.compile(
    r"(?i)((?:[\"']?(?:authorization|api[_-]?key|access[_-]?token|password|passwd|secret|token)[\"']?\s*[:=]\s*)(?:[\"']?))([^\"'\s,}]+)"
)

_CAPTCHA_MARKERS: Tuple[str, ...] = (
    "g-recaptcha",
    "recaptcha",
    "hcaptcha",
    "cf-turnstile",
    "challenges.cloudflare.com",
    "verify you are human",
    "are you human",
    "captcha",
    "arkoselabs",
    "funcaptcha",
    "altcha",
)

_TWO_FACTOR_MARKERS: Tuple[str, ...] = (
    "two-factor",
    "two factor",
    "2-step",
    "2fa",
    "one-time passcode",
    "one-time code",
    "one-time-code",
    "verification code",
    "authenticator app",
    "enter the code",
    "enter otp",
    "security code",
)

_INVALID_CREDENTIAL_MARKERS: Tuple[str, ...] = (
    "invalid password",
    "incorrect password",
    "invalid credentials",
    "wrong password",
    "authentication failed",
    "invalid email or password",
    "invalid username or password",
)


def _infer_git_root(start_path: Path) -> Optional[Path]:
    resolved = start_path.resolve()
    candidates = [resolved, *resolved.parents]
    for parent in candidates:
        if (parent / ".git").exists():
            return parent
    return None


def verify_dotenv_gitignored(
    repo_root: Optional[str | Path] = None,
    *,
    dotenv_path: Optional[str | Path] = None,
) -> bool:
    """Return True if `.gitignore` in `repo_root` ignores `.env` after evaluating `!` negations."""
    resolved_root: Optional[Path] = Path(repo_root).resolve() if repo_root is not None else None
    if resolved_root is None and dotenv_path is not None:
        resolved_root = _infer_git_root(Path(dotenv_path))
    if resolved_root is None:
        return False
    gitignore_path = resolved_root / ".gitignore"
    if not gitignore_path.is_file():
        return False

    env_patterns = {".env", "/.env", "*.env", "**/.env"}
    ignored = False
    raw_lines = gitignore_path.read_text(encoding="utf-8", errors="replace").splitlines()
    for raw in raw_lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("!"):
            neg = line[1:].strip()
            if neg in env_patterns:
                ignored = False
        elif line in env_patterns:
            ignored = True
    return ignored


def _strip_unquoted_inline_comment(val: str) -> str:
    in_quote: Optional[str] = None
    escaped = False
    for idx, ch in enumerate(val):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_quote == '"':
            escaped = True
            continue
        if ch in {"'", '"'}:
            if in_quote is None:
                in_quote = ch
            elif in_quote == ch:
                in_quote = None
            continue
        if ch == "#" and in_quote is None and idx > 0 and val[idx - 1].isspace():
            return val[:idx].strip()
    return val.strip()


def _parse_dotenv_file(dotenv_path: Path) -> Dict[str, str]:
    """Parse a `.env` file into a private dictionary without mutating `os.environ`."""
    parsed: Dict[str, str] = {}
    if not dotenv_path.is_file():
        return parsed
    for raw_line in dotenv_path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        clean_key = key.strip()
        clean_val = _strip_unquoted_inline_comment(value.strip())
        if len(clean_val) >= 2 and clean_val[0] == clean_val[-1] and clean_val[0] in {"'", '"'}:
            clean_val = clean_val[1:-1]
        if clean_key:
            parsed[clean_key] = clean_val
    return parsed


class DotEnvCredentialVault:
    """In-memory credential vault backed by `os.environ` + optional gitignored `.env` file.

    Never exposes raw secrets in `__repr__`, `__str__`, logs, or LLM prompts.
    """

    def __init__(
        self,
        *,
        dotenv_path: Optional[str | Path] = None,
        repo_root: Optional[str | Path] = None,
        environ: Optional[Mapping[str, str]] = None,
        enforce_gitignore: bool = True,
    ) -> None:
        self._dotenv_path = Path(dotenv_path).resolve() if dotenv_path is not None else None
        self._repo_root = (
            Path(repo_root).resolve()
            if repo_root is not None
            else (_infer_git_root(self._dotenv_path) if self._dotenv_path is not None else None)
        )
        if self._dotenv_path is not None and self._repo_root is not None and enforce_gitignore:
            if not verify_dotenv_gitignored(self._repo_root, dotenv_path=self._dotenv_path):
                raise CortexaError(
                    f"Security violation: '.env' is NOT ignored in {self._repo_root / '.gitignore'}. "
                    "Add '.env' to .gitignore before loading credentials."
                )

        merged: Dict[str, str] = {}
        if self._dotenv_path is not None:
            merged.update(_parse_dotenv_file(self._dotenv_path))
        source_env = environ if environ is not None else os.environ
        for k, v in source_env.items():
            if v:
                merged[str(k)] = str(v)

        self._secrets: Dict[str, str] = merged
        self._tracked_secret_values: set[str] = {
            v for k, v in merged.items() if len(v) >= 4 and self._is_secret_key(k)
        }

    @staticmethod
    def _is_secret_key(key: str) -> bool:
        upper = key.upper()
        return any(
            marker in upper
            for marker in ("PASS", "TOKEN", "SECRET", "KEY", "AUTH", "COOKIE", "CREDENTIAL")
        )

    @staticmethod
    def fingerprint(secret: str) -> str:
        """Return a non-reversible 8-char SHA-256 prefix for audit correlation."""
        return hashlib.sha256(secret.encode("utf-8")).hexdigest()[:8]

    def get_api_token(self, env_vars: Sequence[str]) -> Optional[Tuple[str, str]]:
        """Return `(env_var_name, token_value)` for the first non-empty API token in `env_vars`."""
        for var_name in env_vars:
            val = self._secrets.get(var_name, "").strip()
            if val:
                if len(val) >= 4:
                    self._tracked_secret_values.add(val)
                return var_name, val
        return None

    def get_login_credentials(
        self, username_env_var: str, password_env_var: str
    ) -> Optional[Tuple[str, str]]:
        """Return `(username, password)` only when both env vars are configured and non-empty."""
        if not username_env_var or not password_env_var:
            return None
        user = self._secrets.get(username_env_var, "").strip()
        pwd = self._secrets.get(password_env_var, "").strip()
        if not user or not pwd:
            return None
        if len(pwd) >= 4:
            self._tracked_secret_values.add(pwd)
        return user, pwd

    def sanitize_text(self, text: str) -> str:
        """Scrub all tracked secret values (including URL-encoded forms) and credential patterns."""
        if not text:
            return ""
        sanitized = str(text)
        variants: list[str] = []
        for secret in self._tracked_secret_values:
            if not secret or len(secret) < 4:
                continue
            variants.append(secret)
            variants.append(_url_quote(secret, safe=""))
            variants.append(_url_quote(secret))
        for variant in sorted(set(variants), key=len, reverse=True):
            if variant and variant in sanitized:
                sanitized = sanitized.replace(variant, REDACTED_PLACEHOLDER)
        sanitized = _BEARER_BASIC_RE.sub(rf"\1{REDACTED_PLACEHOLDER}", sanitized)
        sanitized = _SENSITIVE_ASSIGNMENT_RE.sub(rf"\1{REDACTED_PLACEHOLDER}", sanitized)
        return sanitized

    def assert_no_secrets_in_prompt(self, prompt: str) -> None:
        """Hard guard: raise CortexaError if any loaded secret or secret pattern appears inside an LLM prompt."""
        if not prompt:
            return
        for secret in self._tracked_secret_values:
            if not secret or len(secret) < 4:
                continue
            if (
                secret in prompt
                or _url_quote(secret, safe="") in prompt
                or _url_quote(secret) in prompt
            ):
                raise CortexaError(
                    "Security violation: raw credential/token detected inside LLM prompt payload. "
                    "Never inject secrets into LLM prompts."
                )
        cleaned_prompt = re.sub(
            r"(?i)(?:[\"']?(?:authorization|api[_-]?key|access[_-]?token|password|passwd|secret|token|bearer|basic)[\"']?\s*(?:[:=]\s*|\s+))(?:[\"']?)"
            + re.escape(REDACTED_PLACEHOLDER)
            + r"(?:[\"']?)",
            "",
            prompt,
        ).replace(REDACTED_PLACEHOLDER, "")
        if _BEARER_BASIC_RE.search(cleaned_prompt) or _SENSITIVE_ASSIGNMENT_RE.search(cleaned_prompt):
            raise CortexaError(
                "Security violation: credential/token assignment pattern detected inside LLM prompt payload. "
                "Never inject secrets into LLM prompts."
            )

    def __repr__(self) -> str:
        return (
            f"DotEnvCredentialVault(keys={len(self._secrets)}, "
            f"tracked_secrets={len(self._tracked_secret_values)})"
        )

    def __str__(self) -> str:
        return repr(self)


def detect_auth_challenge(
    url: str, page_text: str, html_snippet: str = ""
) -> AuthChallengeType:
    """Deterministically detect CAPTCHA, 2FA/OTP, invalid credentials, or login wall.

    Strictly detection-only: never attempts to solve or bypass any challenge.
    """
    combined = f"{url}\n{page_text}\n{html_snippet}".lower()

    if any(marker in combined for marker in _CAPTCHA_MARKERS):
        return AuthChallengeType.CAPTCHA

    if any(marker in combined for marker in _TWO_FACTOR_MARKERS):
        return AuthChallengeType.TWO_FACTOR_OTP

    if any(marker in combined for marker in _INVALID_CREDENTIAL_MARKERS):
        return AuthChallengeType.INVALID_CREDENTIALS

    if 'type="password"' in combined or "type='password'" in combined:
        return AuthChallengeType.LOGIN_WALL

    lower_url = url.lower()
    if any(seg in lower_url for seg in ("/login", "/signin", "/sign-in", "/accounts/login")):
        return AuthChallengeType.LOGIN_WALL

    return AuthChallengeType.NONE


class HybridAuthSessionManager:
    """Enforces 4-layer auth: API Token -> Saved CDP Session -> .env Form Login -> Graceful Pause."""

    def __init__(
        self,
        vault: DotEnvCredentialVault,
        *,
        shared_profile_dir: Optional[str | Path] = None,
        cdp_url: Optional[str] = None,
        navigation_timeout_ms: int = 20_000,
    ) -> None:
        self._vault = vault
        self._shared_profile_dir = (
            Path(shared_profile_dir).resolve() if shared_profile_dir is not None else None
        )
        self._cdp_url = cdp_url
        self._navigation_timeout_ms = int(navigation_timeout_ms)

    @property
    def vault(self) -> DotEnvCredentialVault:
        return self._vault

    def _is_page_authenticated(self, page: Any, profile: AuthServiceProfile) -> bool:
        """Check whether the live page already holds a valid authenticated session."""
        current_url = str(getattr(page, "url", "") or "")
        for login_sel in profile.login_wall_selectors:
            try:
                if page.locator(login_sel).first.is_visible(timeout=500):
                    return False
            except Exception as exc:
                _logger.debug(
                    "login_wall_selector check skipped: %s",
                    self._vault.sanitize_text(str(exc)),
                )

        for sel in profile.authenticated_selectors:
            try:
                if page.locator(sel).first.is_visible(timeout=800):
                    return True
            except Exception as exc:
                _logger.debug(
                    "authenticated_selector check skipped: %s",
                    self._vault.sanitize_text(str(exc)),
                )

        if profile.authenticated_url_markers:
            lower_path = urlparse(current_url).path.lower()
            if any(marker.lower() in lower_path for marker in profile.authenticated_url_markers):
                return True

        return False

    def _snapshot_page_signals(self, page: Any) -> Tuple[str, str, str]:
        """Extract `(url, body_text, html_snippet)` safely for challenge detection."""
        url = str(getattr(page, "url", "") or "")
        body_text = ""
        html_snippet = ""
        try:
            body_text = str(page.inner_text("body", timeout=2_000) or "")[:8_192]
        except Exception as exc:
            _logger.debug(
                "body inner_text unavailable: %s",
                self._vault.sanitize_text(str(exc)),
            )
        try:
            html_snippet = str(page.content() or "")[:16_384]
        except Exception as exc:
            _logger.debug(
                "page content unavailable: %s",
                self._vault.sanitize_text(str(exc)),
            )
        return url, body_text, html_snippet

    def _resolve_with_page(
        self, page: Any, profile: AuthServiceProfile
    ) -> AuthResolutionResult:
        """Execute Layers 2 -> 3 -> 4 against a live Playwright Page."""
        warnings: list[str] = []

        page.goto(
            profile.login_url,
            wait_until="domcontentloaded",
            timeout=self._navigation_timeout_ms,
        )

        # Layer 2: Saved SharedChromeCDPHub session check
        if self._is_page_authenticated(page, profile):
            url = str(getattr(page, "url", "") or "")
            return AuthResolutionResult(
                service_name=profile.service_name,
                authenticated=True,
                layer_used=AuthResolutionLayer.SAVED_BROWSER_SESSION,
                challenge_type=AuthChallengeType.NONE,
                requires_human_action=False,
                current_url=self._vault.sanitize_text(url),
                sanitized_message=f"Reused active saved browser session for {profile.service_name}.",
                warnings=tuple(warnings),
            )

        url, body_text, html_snippet = self._snapshot_page_signals(page)
        pre_challenge = detect_auth_challenge(url, body_text, html_snippet)
        if pre_challenge in {AuthChallengeType.CAPTCHA, AuthChallengeType.TWO_FACTOR_OTP}:
            msg = (
                f"Graceful pause: {pre_challenge.value} detected on {profile.service_name} "
                "before login submission. Complete verification manually in the visible browser."
            )
            return AuthResolutionResult(
                service_name=profile.service_name,
                authenticated=False,
                layer_used=AuthResolutionLayer.HUMAN_INTERVENTION_REQUIRED,
                challenge_type=pre_challenge,
                requires_human_action=True,
                current_url=self._vault.sanitize_text(url),
                sanitized_message=self._vault.sanitize_text(msg),
                warnings=tuple(warnings),
            )

        # Layer 3: .env auto-login for standard forms
        creds = self._vault.get_login_credentials(
            profile.username_env_var, profile.password_env_var
        )
        if creds is None:
            msg = (
                f"No saved session and missing .env credentials "
                f"({profile.username_env_var or 'unset'}/{profile.password_env_var or 'unset'}) "
                f"for {profile.service_name}. Sign in manually or configure .env."
            )
            return AuthResolutionResult(
                service_name=profile.service_name,
                authenticated=False,
                layer_used=AuthResolutionLayer.UNAUTHENTICATED,
                challenge_type=pre_challenge,
                requires_human_action=True,
                current_url=self._vault.sanitize_text(url),
                sanitized_message=self._vault.sanitize_text(msg),
                warnings=tuple(warnings),
            )

        username, password = creds
        try:
            user_loc = page.locator(profile.username_selector).first
            pass_loc = page.locator(profile.password_selector).first
            submit_loc = page.locator(profile.submit_selector).first
            user_loc.wait_for(state="visible", timeout=5_000)
            pass_loc.wait_for(state="visible", timeout=5_000)
            user_loc.fill(username)
            pass_loc.fill(password)
            pre_submit_url = str(getattr(page, "url", "") or "")
            submit_loc.click()
            if hasattr(page, "wait_for_function"):
                page.wait_for_function(
                    """(prevUrl) => {
                        if (window.location.href !== prevUrl) return true;
                        if (!document.querySelector('input[type="password"]')) return true;
                        const txt = (document.body && document.body.innerText) || '';
                        return /invalid|incorrect|wrong password|authentication failed|two-factor|one-time|captcha/i.test(txt);
                    }""",
                    arg=pre_submit_url,
                    timeout=self._navigation_timeout_ms,
                )
            else:
                page.wait_for_load_state("domcontentloaded", timeout=self._navigation_timeout_ms)
        except Exception as exc:
            safe_err = self._vault.sanitize_text(str(exc))
            warnings.append(f"Standard form fill/submit error: {safe_err}")
            return AuthResolutionResult(
                service_name=profile.service_name,
                authenticated=False,
                layer_used=AuthResolutionLayer.HUMAN_INTERVENTION_REQUIRED,
                challenge_type=AuthChallengeType.LOGIN_WALL,
                requires_human_action=True,
                current_url=self._vault.sanitize_text(str(getattr(page, "url", "") or "")),
                sanitized_message=f"Form login failed for {profile.service_name}: {safe_err}",
                warnings=tuple(warnings),
            )

        post_url, post_text, post_html = self._snapshot_page_signals(page)
        post_challenge = detect_auth_challenge(post_url, post_text, post_html)

        # Layer 4: Graceful pause on 2FA / OTP / CAPTCHA (strictly zero bypass)
        if post_challenge in {AuthChallengeType.CAPTCHA, AuthChallengeType.TWO_FACTOR_OTP}:
            msg = (
                f"Graceful pause: {post_challenge.value} required for {profile.service_name}. "
                "Zero bypass attempted; complete verification in the visible Chrome tab."
            )
            return AuthResolutionResult(
                service_name=profile.service_name,
                authenticated=False,
                layer_used=AuthResolutionLayer.HUMAN_INTERVENTION_REQUIRED,
                challenge_type=post_challenge,
                requires_human_action=True,
                current_url=self._vault.sanitize_text(post_url),
                sanitized_message=self._vault.sanitize_text(msg),
                warnings=tuple(warnings),
            )

        if post_challenge == AuthChallengeType.INVALID_CREDENTIALS:
            return AuthResolutionResult(
                service_name=profile.service_name,
                authenticated=False,
                layer_used=AuthResolutionLayer.ENV_FORM_LOGIN,
                challenge_type=AuthChallengeType.INVALID_CREDENTIALS,
                requires_human_action=True,
                current_url=self._vault.sanitize_text(post_url),
                sanitized_message=f"Credentials rejected by {profile.service_name}; update .env.",
                warnings=tuple(warnings),
            )

        if self._is_page_authenticated(page, profile):
            return AuthResolutionResult(
                service_name=profile.service_name,
                authenticated=True,
                layer_used=AuthResolutionLayer.ENV_FORM_LOGIN,
                challenge_type=AuthChallengeType.NONE,
                requires_human_action=False,
                current_url=self._vault.sanitize_text(post_url),
                sanitized_message=f"Authenticated {profile.service_name} via .env standard form login.",
                warnings=tuple(warnings),
            )

        return AuthResolutionResult(
            service_name=profile.service_name,
            authenticated=False,
            layer_used=AuthResolutionLayer.HUMAN_INTERVENTION_REQUIRED,
            challenge_type=post_challenge,
            requires_human_action=True,
            current_url=self._vault.sanitize_text(post_url),
            sanitized_message=(
                f"Post-login state for {profile.service_name} not verified as authenticated; "
                "inspect visible browser."
            ),
            warnings=tuple(warnings),
        )

    def resolve_auth(
        self,
        profile: AuthServiceProfile,
        *,
        page: Optional[Any] = None,
        headless: bool = False,
    ) -> AuthResolutionResult:
        """Resolve authentication for `profile` using the strict 4-layer waterfall."""
        # Layer 1: API Token Priority (zero browser overhead)
        token_hit = self._vault.get_api_token(profile.api_token_env_vars)
        if token_hit is not None:
            var_name, secret_val = token_hit
            fp = self._vault.fingerprint(secret_val)
            return AuthResolutionResult(
                service_name=profile.service_name,
                authenticated=True,
                layer_used=AuthResolutionLayer.API_TOKEN,
                challenge_type=AuthChallengeType.NONE,
                requires_human_action=False,
                current_url="",
                token_env_var=var_name,
                token_fingerprint=fp,
                sanitized_message=(
                    f"Authenticated {profile.service_name} via API token env var "
                    f"'{var_name}' (sha256:{fp})."
                ),
            )

        if page is not None:
            return self._resolve_with_page(page, profile)

        resolved_cdp = self._cdp_url
        if not resolved_cdp and self._shared_profile_dir is not None:
            discovered = discover_running_hub(self._shared_profile_dir)
            if discovered is not None:
                resolved_cdp = discovered.cdp_url
            else:
                hub = SharedChromeCDPHub(
                    profile_dir=self._shared_profile_dir,
                    headless=headless,
                )
                endpoint = hub.ensure_running()
                resolved_cdp = endpoint.cdp_url

        if not resolved_cdp:
            return AuthResolutionResult(
                service_name=profile.service_name,
                authenticated=False,
                layer_used=AuthResolutionLayer.UNAUTHENTICATED,
                challenge_type=AuthChallengeType.LOGIN_WALL,
                requires_human_action=True,
                sanitized_message=(
                    f"No API token and no browser/CDP hub configured for {profile.service_name}."
                ),
            )

        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.connect_over_cdp(resolved_cdp)
            context = browser.contexts[0] if browser.contexts else browser.new_context()
            tab = context.new_page()
            result: Optional[AuthResolutionResult] = None
            try:
                result = self._resolve_with_page(tab, profile)
            finally:
                should_close = True if result is None else (not result.requires_human_action)
                if should_close:
                    try:
                        tab.close()
                    except Exception as exc:
                        _logger.debug(
                            "CDP tab cleanup skipped: %s",
                            self._vault.sanitize_text(str(exc)),
                        )
            return result
