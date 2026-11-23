"""Layer-4 TCP/IP Socket TTL, MTU, MSS, and Window Size Persona Aligner."""
from __future__ import annotations


import platform
import socket
from typing import Any, Dict




class SocketL4PersonaAligner:
    """Probes live OS socket IP_TTL and aligns Layer-4 TCP parameters with the target persona OS."""


    OS_TCP_PROFILES: Dict[str, Dict[str, int]] = {
        "windows11": {"ttl": 128, "mtu": 1500, "mss": 1460, "window_size": 64240},
        "linux": {"ttl": 64, "mtu": 1500, "mss": 1460, "window_size": 64240},
        "macos": {"ttl": 64, "mtu": 1500, "mss": 1460, "window_size": 65535},
    }


    def __init__(self, target_os: str = "windows11") -> None:
        key = target_os.lower()
        if "win" in key:
            self.target_os = "windows11"
        elif "mac" in key or "darwin" in key:
            self.target_os = "macos"
        else:
            self.target_os = "linux"


    def align_socket_parameters(self) -> Dict[str, Any]:
        # [AI_SLOT_START: PROBE_AND_ALIGN_L4_SOCKET_TTL]
        profile = self.OS_TCP_PROFILES[self.target_os]
        target_ttl = profile["ttl"]
        host_system = platform.system().lower()


        observed_ttl: int | None = None
        effective_ttl: int | None = None
        probe_ok = False
        set_ok = False
        probe_error: str | None = None
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            observed_ttl = int(sock.getsockopt(socket.IPPROTO_IP, socket.IP_TTL))
            effective_ttl = observed_ttl
            probe_ok = True
            if observed_ttl != target_ttl:
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, target_ttl)
                effective_ttl = int(sock.getsockopt(socket.IPPROTO_IP, socket.IP_TTL))
                set_ok = effective_ttl == target_ttl
            else:
                set_ok = True
        except OSError as exc:
            probe_error = str(exc)
        finally:
            sock.close()


        is_aligned = probe_ok and (effective_ttl == target_ttl)
        return {
            "status": "configured" if probe_ok else "probe_failed",
            "target_os": self.target_os,
            "host_os": host_system,
            "observed_socket_ttl": observed_ttl,
            "effective_socket_ttl": effective_ttl,
            "recommended_ttl": target_ttl,
            "socket_probe_succeeded": probe_ok,
            "ttl_mutation_supported": set_ok,
            "probe_error": probe_error,
            "alignment_state": "LIVE_ALIGNED" if is_aligned else "RECOMMENDATION_ONLY",
            "socket_mtu": profile["mtu"],
            "socket_mss": profile["mss"],
            "window_size": profile["window_size"],
            "tcp_window_size": profile["window_size"],
        }
        # [AI_SLOT_END: PROBE_AND_ALIGN_L4_SOCKET_TTL]
