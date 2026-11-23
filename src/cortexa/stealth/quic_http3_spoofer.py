"""IETF RFC 9000 QUIC Transport Parameters & RFC 9114 HTTP/3 Fingerprint Spoofer."""

from __future__ import annotations





from dataclasses import dataclass

from typing import Dict, List









@dataclass(frozen=True)

class QUICTransportProfile:

    max_idle_timeout_ms: int = 30000

    max_udp_payload_size: int = 1472

    initial_max_data: int = 15_728_640

    initial_max_stream_data_bidi_local: int = 6_291_456

    initial_max_stream_data_bidi_remote: int = 6_291_456

    initial_max_stream_data_uni: int = 6_291_456

    initial_max_streams_bidi: int = 100

    initial_max_streams_uni: int = 103

    active_connection_id_limit: int = 8

    grease_param_id: int = 27 + 31 * 7









class QUICHTTP3Spoofer:

    """Aligns RFC 9000 QUIC transport parameters with Chrome 131 and prevents UDP QUIC leaks over TCP-only proxies."""





    @staticmethod

    def is_valid_quic_grease_id(param_id: int) -> bool:

        return param_id >= 27 and ((param_id - 27) % 31 == 0)





    def build_chrome_quic_profile(self, grease_index: int = 7) -> QUICTransportProfile:

        gid = 27 + 31 * max(0, int(grease_index))

        return QUICTransportProfile(grease_param_id=gid)





    @staticmethod

    def should_disable_quic_for_proxy(proxy_url: str | None) -> bool:

        if not proxy_url:

            return False

        low = proxy_url.strip().lower()

        return low.startswith(("http://", "https://", "socks5://", "socks5h://", "socks4://", "socks4a://"))





    def get_chromium_quic_flags(self, proxy_url: str | None = None) -> List[str]:

        if self.should_disable_quic_for_proxy(proxy_url):

            return ["--disable-quic"]

        return ["--enable-quic", "--quic-version=h3"]





    def to_transport_dict(self, profile: QUICTransportProfile) -> Dict[str, int]:

        return {

            "max_idle_timeout": profile.max_idle_timeout_ms,

            "max_udp_payload_size": profile.max_udp_payload_size,

            "initial_max_data": profile.initial_max_data,

            "initial_max_stream_data_bidi_local": profile.initial_max_stream_data_bidi_local,

            "active_connection_id_limit": profile.active_connection_id_limit,

            f"grease_{profile.grease_param_id}": 1,

        }
