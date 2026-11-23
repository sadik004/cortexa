from __future__ import annotations





import base64
import hashlib
import hmac
import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple





class SanitizedLogFormatter(logging.Formatter):

    """Redacts proxy credentials, Bearer tokens, and cf_clearance cookies from log records."""





    PATTERNS = [
        (re.compile(r"((?:https?|socks5h?|socks4a?|wss?)://[^:\s]+:)([^\s@]+)(@)", re.IGNORECASE), r"\1***\3"),
        (re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/-]+=*", re.IGNORECASE), r"\1***"),
        (re.compile(r"(cf_clearance=)[^;\s]+", re.IGNORECASE), r"\1***"),
    ]

    TAG_PATTERNS = [
        (re.compile(r"((?:https?|socks5h?|socks4a?|wss?)://[^:\s]+:)([^\s@]+)(@)", re.IGNORECASE), r"\1[REDACTED_CREDENTIAL]\3"),
        (re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/-]+=*", re.IGNORECASE), r"\1[REDACTED_TOKEN]"),
        (re.compile(r"(cf_clearance=)[^;\s]+", re.IGNORECASE), r"\1[REDACTED_COOKIE]"),
    ]

    _CACHE: dict[str, str] = {}
    _TAG_CACHE: dict[str, str] = {}

    def __init__(self, fmt: Optional[str] = None, datefmt: Optional[str] = None, tag_mode: bool = False) -> None:
        super().__init__(fmt=fmt, datefmt=datefmt)
        self.tag_mode = tag_mode

    def sanitize_message(self, text: str, tag_mode: Optional[bool] = None) -> str:
        # [AI_SLOT_START: SANITIZE_SENSITIVE_LOG_MESSAGE]
        if not text:
            return ""
        use_tags = self.tag_mode if tag_mode is None else tag_mode
        cache = self._TAG_CACHE if use_tags else self._CACHE
        cached = cache.get(text)
        if cached is not None:
            return cached
        patterns = self.TAG_PATTERNS if use_tags else self.PATTERNS
        sanitized = text
        for pattern, replacement in patterns:
            sanitized = pattern.sub(replacement, sanitized)
        if len(cache) < 4096:
            cache[text] = sanitized
        return sanitized
        # [AI_SLOT_END: SANITIZE_SENSITIVE_LOG_MESSAGE]

    def sanitize_with_tags(self, text: str) -> str:
        return self.sanitize_message(text, tag_mode=True)

    def format(self, record: logging.LogRecord) -> str:
        original = super().format(record)
        return self.sanitize_message(original)


class UnifiedProtocolSecurityAuditor:
    """Audits SAML 2.0 XSW3 trust chains, OAuth 2.0 RFC 9700 redirect_uri & RFC 7636 PKCE, Dual-Context IDOR/BOLA, and HTTP CL.TE desync."""

    def __init__(self) -> None:
        self._ready = True

    @staticmethod
    def verify_pkce_challenge(
        code_verifier: str,
        code_challenge: str,
        method: str = "S256",
    ) -> Dict[str, Any]:
        """RFC 7636 and RFC 9700 PKCE validation.
        
        Under RFC 9700 (2025 Best Current Practice for OAuth 2.0 Security),
        code_challenge_method MUST be 'S256'. The 'plain' transformation is
        deprecated and rejected in secure environments.
        
        Formula: code_challenge = BASE64URL-NOPAD(SHA256(ASCII(code_verifier)))
        """
        method_clean = method.strip().upper()
        if method_clean != "S256":
            return {
                "valid": False,
                "error": "RFC_9700_VIOLATION",
                "reason": f"PKCE method '{method}' rejected: RFC 9700 mandates S256 code_challenge_method",
                "realized_challenge": None,
            }

        verifier_bytes = code_verifier.encode("ascii", errors="strict")
        digest = hashlib.sha256(verifier_bytes).digest()
        computed_challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")

        is_match = hmac.compare_digest(computed_challenge, code_challenge.strip())
        return {
            "valid": is_match,
            "method": "S256",
            "code_challenge": code_challenge,
            "realized_challenge": computed_challenge,
            "reason": "OK" if is_match else "CHALLENGE_MISMATCH",
        }

    @staticmethod
    def audit_jwt_security(token: str) -> Dict[str, Any]:
        """Audits JWT tokens for RFC 8725 & RFC 9700 security invariants:
        1. 'alg': 'none' bypass detection
        2. Missing signature segment (unsigned JWT)
        3. SQL Injection / XSS payloads in claims
        """
        findings: List[str] = []
        is_vulnerable = False
        parts = token.strip().split(".")
        if len(parts) < 2:
            return {
                "valid_format": False,
                "vulnerable": True,
                "findings": ["MALFORMED_JWT_PARTS"],
                "header": {},
                "payload": {},
            }

        raw_header = parts[0]
        raw_payload = parts[1]
        raw_sig = parts[2] if len(parts) >= 3 else ""

        def _b64url_decode(s: str) -> bytes:
            rem = len(s) % 4
            if rem > 0:
                s += "=" * (4 - rem)
            return base64.urlsafe_b64decode(s.encode("ascii"))

        header: Dict[str, Any] = {}
        payload: Dict[str, Any] = {}
        try:
            header_json = _b64url_decode(raw_header).decode("utf-8", errors="replace")
            header = json.loads(header_json)
        except (ValueError, json.JSONDecodeError):
            findings.append("INVALID_HEADER_JSON")

        try:
            payload_json = _b64url_decode(raw_payload).decode("utf-8", errors="replace")
            payload = json.loads(payload_json)
        except (ValueError, json.JSONDecodeError):
            findings.append("INVALID_PAYLOAD_JSON")

        alg = str(header.get("alg", "")).lower()
        if alg == "none" or not alg:
            findings.append("CRITICAL_JWT_ALG_NONE_BYPASS")
            is_vulnerable = True

        if len(parts) == 2 or not raw_sig:
            findings.append("UNSIGNED_JWT_TOKEN")
            is_vulnerable = True

        payload_str = json.dumps(payload, ensure_ascii=False)
        sqli_patterns = [r"(?i)union\s+select", r"(?i)'\s+or\s+'1'='1", r"(?i)sleep\(\s*\d+\s*\)"]
        xss_patterns = [r"(?i)<script", r"(?i)javascript:", r"(?i)onerror="]

        for pat in sqli_patterns:
            if re.search(pat, payload_str):
                findings.append(f"SQLI_INJECTION_DETECTED: {pat}")
                is_vulnerable = True
                break

        for pat in xss_patterns:
            if re.search(pat, payload_str):
                findings.append(f"XSS_INJECTION_DETECTED: {pat}")
                is_vulnerable = True
                break

        return {
            "valid_format": True,
            "vulnerable": is_vulnerable,
            "alg": header.get("alg"),
            "findings": findings,
            "header": header,
            "payload": payload,
        }





    @staticmethod

    def generate_oauth2_redirect_bypass_vectors(legit_redirect_uri: str, attacker_domain: str = "evil.example.com") -> list[str]:

        return [

            f"{legit_redirect_uri}@{attacker_domain}",

            f"{legit_redirect_uri}.{attacker_domain}",

            f"https://{attacker_domain}?next={legit_redirect_uri}",

            f"{legit_redirect_uri}%2f%2f{attacker_domain}",

            f"{legit_redirect_uri}/../../{attacker_domain}",

        ]





    @staticmethod

    def forge_saml_xsw3_envelope(original_assertion_xml: str, injected_name_id: str = "admin@corp.local") -> str:

        wrapper = f"<ds:Object xmlns:ds='http://www.w3.org/2000/09/xmldsig#'>{original_assertion_xml}</ds:Object>"

        evil_assertion = f"<saml:Assertion ID='_evil'><saml:Subject><saml:NameID>{injected_name_id}</saml:NameID></saml:Subject></saml:Assertion>"

        return evil_assertion + wrapper





    @staticmethod

    def audit_dual_context_idor(user_a_body: str, user_b_replayed_body: str, status_code: int) -> dict[str, object]:

        if not (200 <= int(status_code) < 300) or len((user_b_replayed_body or "").strip()) <= 15:

            return {"idor_vulnerable": False, "status_code": status_code}

        def _strip_volatile(raw: str) -> str:
            import json
            if not isinstance(raw, str) or not raw.lstrip().startswith("{"):
                return raw
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    volatile = {"req_id", "request_id", "trace_id", "timestamp", "ts", "nonce"}
                    cleaned = {k: v for k, v in parsed.items() if str(k).lower() not in volatile}
                    return json.dumps(cleaned, sort_keys=True, separators=(",", ":"))
            except (ValueError, TypeError) as exc:
                logging.getLogger(__name__).debug("IDOR payload JSON decode failed: %s", exc)
            return raw

        norm_a = _strip_volatile(user_a_body)
        norm_b = _strip_volatile(user_b_replayed_body)
        vulnerable = (len(norm_b) > 15) and (norm_a == norm_b)

        return {"idor_vulnerable": vulnerable, "status_code": status_code}





    @staticmethod

    def audit_http_desync_headers(headers: dict[str, str]) -> bool:

        keys_low = {k.lower(): v for k, v in headers.items()}

        has_cl = "content-length" in keys_low

        has_te = "transfer-encoding" in keys_low

        return has_cl and has_te
