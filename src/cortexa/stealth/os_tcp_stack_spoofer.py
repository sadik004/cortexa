from __future__ import annotations

from dataclasses import dataclass
import socket
from typing import Dict


@dataclass(frozen=True)
class TCPStackProfile:
    os_family: str
    initial_ttl: int
    mss: int
    window_size: int
    window_scale: int
    options_layout: str
    df_flag: bool = True

    def to_p0f_signature(self) -> str:
        quirks = "df,id+" if self.df_flag else "id-"
        return (
            f"4:{self.initial_ttl}:0:{self.mss}:"
            f"{self.window_size},{self.window_scale}:{self.options_layout}:{quirks}:0"
        )


OS_TCP_PROFILES: Dict[str, TCPStackProfile] = {
    "Win32": TCPStackProfile(
        os_family="Win32",
        initial_ttl=128,
        mss=1460,
        window_size=64240,
        window_scale=8,
        options_layout="mss,nop,ws,nop,nop,sok",
    ),
    "MacIntel": TCPStackProfile(
        os_family="MacIntel",
        initial_ttl=64,
        mss=1460,
        window_size=65535,
        window_scale=6,
        options_layout="mss,nop,ws,nop,nop,ts,sok,eol+1",
    ),
    "Linux": TCPStackProfile(
        os_family="Linux",
        initial_ttl=64,
        mss=1460,
        window_size=64240,
        window_scale=7,
        options_layout="mss,sok,ts,nop,ws",
    ),
    "Android": TCPStackProfile(
        os_family="Android",
        initial_ttl=64,
        mss=1460,
        window_size=65535,
        window_scale=8,
        options_layout="mss,sok,ts,nop,ws",
    ),
}


class OSTCPStackSpoofer:
    """Aligns outbound socket TCP/IP parameters (TTL, RCVBUF, MSS, p0f signature) with the target OS persona."""

    def get_profile(self, os_platform: str = "Win32") -> TCPStackProfile:
        if os_platform in OS_TCP_PROFILES:
            return OS_TCP_PROFILES[os_platform]
        low = (os_platform or "").strip().lower()
        if low in ("mac", "darwin", "macintel", "macos"):
            return OS_TCP_PROFILES["MacIntel"]
        if low == "android":
            return OS_TCP_PROFILES["Android"]
        if low in ("linux", "ubuntu"):
            return OS_TCP_PROFILES["Linux"]
        return OS_TCP_PROFILES["Win32"]

    def tune_socket(
        self, sock: socket.socket, os_platform: str = "Win32"
    ) -> Dict[str, int | str | bool]:
        prof = self.get_profile(os_platform)
        ttl_applied = False
        rcvbuf_applied = False
        try:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, prof.initial_ttl)
            ttl_applied = True
        except OSError:
            ttl_applied = False

        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, prof.window_size)
            rcvbuf_applied = True
        except OSError:
            rcvbuf_applied = False

        observed_ttl = prof.initial_ttl
        try:
            observed_ttl = int(sock.getsockopt(socket.IPPROTO_IP, socket.IP_TTL))
        except OSError:
            observed_ttl = prof.initial_ttl

        return {
            "os_family": prof.os_family,
            "target_ttl": prof.initial_ttl,
            "observed_ttl": observed_ttl,
            "ttl_applied": ttl_applied,
            "rcvbuf_applied": rcvbuf_applied,
            "p0f_signature": prof.to_p0f_signature(),
        }

    @staticmethod
    def verify_ua_ttl_coherence(user_agent: str, observed_ttl: int) -> bool:
        ua_low = (user_agent or "").lower()
        ttl = int(observed_ttl)
        if "windows nt" in ua_low:
            return 65 <= ttl <= 128
        if "macintosh" in ua_low or "mac os x" in ua_low:
            return 32 <= ttl <= 64
        if "linux" in ua_low or "x11" in ua_low or "android" in ua_low:
            return 32 <= ttl <= 64
        return True
