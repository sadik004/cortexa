"""Autonomous Multi-Step Login, IETF RFC 6238 TOTP 2FA Generator & Cognitive Form Navigator (TAB 104)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import html as html_lib
import re
import struct
import time
from typing import Dict


HIDDEN_INPUT_RE = re.compile(
    r"""<input\b(?:[^>"']|"[^"]*"|'[^']*')*\btype\s*=\s*(?:["']hidden["']|hidden)(?:[^>"']|"[^"]*"|'[^']*')*>""",
    re.IGNORECASE,
)
NAME_ATTR_RE = re.compile(
    r"""(?:^|\s)name\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""",
    re.IGNORECASE,
)
VALUE_ATTR_RE = re.compile(
    r"""(?:^|\s)value\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""",
    re.IGNORECASE,
)


class CognitiveFormAuthAgent:
    """Implements RFC 6238 TOTP 2FA code generation, CSRF hidden input extraction, and multi-step form payload synthesis."""

    @staticmethod
    def generate_totp(
        base32_secret: str,
        timestamp: float | None = None,
        digits: int = 6,
        period: int = 30,
        algorithm: str = "sha1",
    ) -> str:
        clean = base32_secret.strip().replace(" ", "").replace("-", "").upper()
        pad_len = (8 - (len(clean) % 8)) % 8
        key = base64.b32decode(clean + ("=" * pad_len))
        ts = time.time() if timestamp is None else float(timestamp)
        counter = int(ts // period)
        msg = struct.pack(">Q", counter)
        algo_map = {"sha1": hashlib.sha1, "sha256": hashlib.sha256, "sha512": hashlib.sha512}
        hash_fn = algo_map.get(algorithm.lower())
        if hash_fn is None:
            raise ValueError(f"Unsupported TOTP algorithm: {algorithm}")
        digest = hmac.new(key, msg, hash_fn).digest()
        offset = digest[-1] & 0x0F
        binary = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
        otp = binary % (10 ** int(digits))
        return str(otp).zfill(int(digits))

    @staticmethod
    def extract_hidden_csrf_fields(form_html: str) -> Dict[str, str]:
        fields: Dict[str, str] = {}
        for tag in HIDDEN_INPUT_RE.findall(form_html or ""):
            nm = NAME_ATTR_RE.search(tag)
            val = VALUE_ATTR_RE.search(tag)
            if nm:
                name_val = next((g for g in nm.groups() if g is not None), "")
                raw_val = next((g for g in val.groups() if g is not None), "") if val else ""
                if name_val:
                    fields[html_lib.unescape(name_val)] = html_lib.unescape(raw_val)
        return fields

    def build_authenticated_form_payload(
        self,
        form_html: str,
        username_field: str,
        username: str,
        password_field: str,
        password: str,
        totp_field: str | None = None,
        totp_secret: str | None = None,
        timestamp: float | None = None,
    ) -> Dict[str, str]:
        payload = self.extract_hidden_csrf_fields(form_html)
        payload[username_field] = username
        payload[password_field] = password
        if totp_field and totp_secret:
            payload[totp_field] = self.generate_totp(totp_secret, timestamp=timestamp)
        return payload
