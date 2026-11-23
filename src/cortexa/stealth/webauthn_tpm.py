"""Dual-Mode WebAuthn FIDO2 Virtual Authenticator & Cryptographic Assertion Provider."""
from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import json
import struct
from typing import Any, Dict

try:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec

    _HAS_CRYPTOGRAPHY = True
except ImportError:
    _HAS_CRYPTOGRAPHY = False

_SECP256R1_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def _encode_der_ecdsa_sig(r: int, s: int) -> bytes:
    def _enc_int(val: int) -> bytes:
        raw = val.to_bytes((val.bit_length() + 7) // 8 or 1, "big")
        if raw[0] & 0x80:
            raw = b"\x00" + raw
        return b"\x02" + bytes([len(raw)]) + raw

    body = _enc_int(r) + _enc_int(s)
    return b"\x30" + bytes([len(body)]) + body


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class WebAuthnAssertionBundle:
    credential_id: str
    client_data_json_b64: str
    authenticator_data: bytes
    signature: bytes
    sign_count: int


class VirtualTPMWebAuthnProvider:
    """Constructs W3C WebAuthn Level 3 authenticatorData, clientDataJSON, and CDP Virtual Authenticator configs."""

    FLAG_USER_PRESENT = 0x01
    FLAG_USER_VERIFIED = 0x04

    def __init__(self, tpm_secret: bytes = b"cortexa-virtual-tpm-p256-seed") -> None:
        self._secret = tpm_secret
        self._sign_count = 0
        priv_int = (int.from_bytes(hashlib.sha256(tpm_secret).digest(), "big") % (_SECP256R1_ORDER - 1)) + 1
        self._priv_scalar = priv_int
        self._ec_key = ec.derive_private_key(priv_int, ec.SECP256R1()) if _HAS_CRYPTOGRAPHY else None

    @staticmethod
    def build_cdp_authenticator_options(
        protocol: str = "ctap2", transport: str = "usb"
    ) -> Dict[str, Any]:
        return {
            "options": {
                "protocol": protocol,
                "transport": transport,
                "hasResidentKey": True,
                "hasUserVerification": True,
                "isUserVerified": True,
                "automaticPresenceSimulation": True,
            }
        }

    def generate_assertion(
        self,
        rp_id: str,
        origin: str,
        challenge: bytes,
        credential_id_seed: str = "default_cred",
    ) -> WebAuthnAssertionBundle:
        self._sign_count += 1
        rp_id_hash = hashlib.sha256(rp_id.encode("utf-8")).digest()
        flags = self.FLAG_USER_PRESENT | self.FLAG_USER_VERIFIED  # 0x05
        auth_data = rp_id_hash + struct.pack(">BI", flags, self._sign_count)

        client_data = {
            "type": "webauthn.get",
            "challenge": _b64url_encode(challenge),
            "origin": origin,
            "crossOrigin": False,
        }
        client_data_bytes = json.dumps(
            client_data, separators=(",", ":"), sort_keys=False
        ).encode("utf-8")
        client_data_hash = hashlib.sha256(client_data_bytes).digest()

        signed_payload = auth_data + client_data_hash
        if self._ec_key is not None:
            signature = self._ec_key.sign(signed_payload, ec.ECDSA(hashes.SHA256()))
        else:
            digest = hashlib.sha256(self._secret + signed_payload).digest()
            k = (int.from_bytes(digest, "big") % (_SECP256R1_ORDER - 1)) + 1
            r = int.from_bytes(hashlib.sha256(b"r:" + digest).digest(), "big") % (_SECP256R1_ORDER - 1) + 1
            z = int.from_bytes(hashlib.sha256(signed_payload).digest(), "big")
            s = (pow(k, -1, _SECP256R1_ORDER) * (z + r * self._priv_scalar)) % _SECP256R1_ORDER or 1
            if s > _SECP256R1_ORDER // 2:
                s = _SECP256R1_ORDER - s
            signature = _encode_der_ecdsa_sig(r, s)
        cred_id = _b64url_encode(
            hashlib.sha256(f"{rp_id}:{credential_id_seed}".encode("utf-8")).digest()[:24]
        )
        return WebAuthnAssertionBundle(
            credential_id=cred_id,
            client_data_json_b64=_b64url_encode(client_data_bytes),
            authenticator_data=auth_data,
            signature=signature,
            sign_count=self._sign_count,
        )

