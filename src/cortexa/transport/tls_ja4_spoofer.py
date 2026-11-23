"""FoxIO JA4 TLS ClientHello Compiler & RFC 9113 HTTP/2 Akamai Fingerprint Spoofer."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any, Callable, Dict, Optional, Sequence, Tuple


@dataclass(frozen=True)
class TLSAndHTTP2Profile:
    browser_family: str
    impersonate_target: str
    ja4_fingerprint: str
    akamai_http2_fingerprint: str
    pseudo_header_order: Tuple[str, str, str, str]


class TLSJA4AndHTTP2Spoofer:
    """Compiles FoxIO JA4 TLS fingerprints and enforces coherent HTTP/2 Akamai profiles."""

    GREASE_VALUES = frozenset({
        0x0A0A, 0x1A1A, 0x2A2A, 0x3A3A, 0x4A4A, 0x5A5A, 0x6A6A, 0x7A7A,
        0x8A8A, 0x9A9A, 0xAAAA, 0xBABA, 0xCACA, 0xDADA, 0xEAEA, 0xFAFA,
    })

    BROWSER_PROFILES: Dict[str, Dict[str, Any]] = {
        "chrome124": {
            "family": "chrome",
            "ciphers": (0x1301, 0x1302, 0x1303, 0xC02B, 0xC02F, 0xC02C, 0xC030, 0xCCA9, 0xCCA8, 0xC013, 0xC014, 0x009C, 0x009D, 0x002F, 0x0035),
            "extensions": (0x0000, 0x0017, 0xFF01, 0x000A, 0x000B, 0x0023, 0x0010, 0x0005, 0x000D, 0x0012, 0x0033, 0x002D, 0x002B, 0x001B, 0x0015, 0x4469),
            "sig_algs": (0x0403, 0x0804, 0x0401, 0x0503, 0x0805, 0x0501, 0x0806, 0x0601),
            "akamai_h2": "1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p",
            "pseudo_order": (":method", ":authority", ":scheme", ":path"),
        },
        "safari17": {
            "family": "safari",
            "ciphers": (0x1301, 0x1302, 0x1303, 0xC02C, 0xC02B, 0xCCA9, 0xC030, 0xC02F, 0xCCA8, 0xC00A, 0xC009, 0xC014, 0xC013),
            "extensions": (0x0000, 0x0017, 0xFF01, 0x000A, 0x000B, 0x0010, 0x0005, 0x000D, 0x0033, 0x002D, 0x002B),
            "sig_algs": (0x0403, 0x0804, 0x0401, 0x0503, 0x0805, 0x0501),
            "akamai_h2": "2:0;4:4194304;3:100|10485760|0|m,s,p,a",
            "pseudo_order": (":method", ":scheme", ":path", ":authority"),
        },
    }

    def __init__(self, request_factory: Optional[Callable[..., Any]] = None) -> None:
        self._request_factory = request_factory
        self._cache: Dict[str, TLSAndHTTP2Profile] = {}
        # Pre-populate cache for defined browser profiles
        for target, spec in self.BROWSER_PROFILES.items():
            ja4 = self.compute_ja4(spec["ciphers"], spec["extensions"], spec["sig_algs"])
            self._cache[target] = TLSAndHTTP2Profile(
                browser_family=spec["family"],
                impersonate_target=target,
                ja4_fingerprint=ja4,
                akamai_http2_fingerprint=spec["akamai_h2"],
                pseudo_header_order=spec["pseudo_order"],
            )

    @classmethod
    def compute_ja4(
        cls,
        ciphers: Sequence[int],
        extensions: Sequence[int],
        sig_algs: Sequence[int],
        *,
        protocol: str = "t",
        tls_version: str = "13",
        has_sni: bool = True,
        alpn: str = "h2",
    ) -> str:
        clean_ciphers = [c for c in ciphers if c not in cls.GREASE_VALUES]
        clean_exts = [e for e in extensions if e not in cls.GREASE_VALUES]
        sni_char = "d" if has_sni else "i"
        alnum = "".join(ch for ch in (alpn or "") if ch.isalnum())
        if len(alnum) >= 2:
            alpn_tok = f"{alnum[0]}{alnum[-1]}"
        elif len(alnum) == 1:
            alpn_tok = f"{alnum[0]}0"
        else:
            alpn_tok = "00"
        ja4_a = f"{protocol[:1]}{tls_version[:2]}{sni_char}{min(99, len(clean_ciphers)):02d}{min(99, len(clean_exts)):02d}{alpn_tok}"

        sorted_cipher_hex = ",".join(f"{c:04x}" for c in sorted(clean_ciphers))
        ja4_b = hashlib.sha256(sorted_cipher_hex.encode("ascii")).hexdigest()[:12]

        hashable_exts = [e for e in clean_exts if e not in (0x0000, 0x0010)]
        sorted_ext_hex = ",".join(f"{e:04x}" for e in sorted(hashable_exts))
        sig_hex = ",".join(f"{s:04x}" for s in sig_algs)
        c_payload = f"{sorted_ext_hex}_{sig_hex}" if sig_hex else sorted_ext_hex
        ja4_c = hashlib.sha256(c_payload.encode("ascii")).hexdigest()[:12]

        return f"{ja4_a}_{ja4_b}_{ja4_c}"

    def resolve_profile(self, user_agent: str) -> TLSAndHTTP2Profile:
        ua_low = (user_agent or "").lower()
        target = "safari17" if ("safari" in ua_low and "chrome" not in ua_low and "chromium" not in ua_low) else "chrome124"
        return self._cache[target]

    def build_request(self, user_agent: str, *args: Any, **kwargs: Any) -> Any:
        prof = self.resolve_profile(user_agent)
        if self._request_factory is not None:
            return self._request_factory(prof.impersonate_target, *args, **kwargs)
        return {
            "impersonate": prof.impersonate_target,
            "ja4_fingerprint": prof.ja4_fingerprint,
            "akamai_http2_fingerprint": prof.akamai_http2_fingerprint,
            "pseudo_header_order": prof.pseudo_header_order,
            "args": args,
            "kwargs": kwargs,
        }

