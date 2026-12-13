"""Locked 5-Gate Verification Suite for TAB 97: OS Layer-4 TCP/IP Socket Stack & p0f v3 Aligner."""
from __future__ import annotations

from pathlib import Path
import socket
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.os_tcp_stack_spoofer import (
    OS_TCP_PROFILES,
    OSTCPStackSpoofer,
    TCPStackProfile,
)


def test_os_tcp_stack_spoofer_socket_tuning_and_p0f() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 11 specification document."""
    spoofer = OSTCPStackSpoofer()
    win_prof = spoofer.get_profile("Win32")
    assert win_prof.initial_ttl == 128
    assert win_prof.window_size == 64240
    assert win_prof.to_p0f_signature().startswith("4:128:0:1460:64240,8:")

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        res = spoofer.tune_socket(sock, "Win32")
        assert res["target_ttl"] == 128
        assert res["observed_ttl"] == 128
    finally:
        sock.close()

    assert spoofer.verify_ua_ttl_coherence("Mozilla/5.0 (Windows NT 10.0)", 128) is True
    assert spoofer.verify_ua_ttl_coherence("Mozilla/5.0 (Windows NT 10.0)", 64) is False
    assert spoofer.verify_ua_ttl_coherence("Mozilla/5.0 (Macintosh; Intel Mac OS X)", 64) is True


def test_gate_a_profile_integrity_and_p0f_signature() -> None:
    spoofer = OSTCPStackSpoofer()
    win_prof = spoofer.get_profile("Win32")
    mac_prof = spoofer.get_profile("MacIntel")

    assert win_prof.os_family == "Win32"
    assert win_prof.initial_ttl == 128
    assert win_prof.mss == 1460
    assert win_prof.window_size == 64240
    assert win_prof.window_scale == 8
    assert win_prof.options_layout == "mss,nop,ws,nop,nop,sok"

    assert mac_prof.os_family == "MacIntel"
    assert mac_prof.initial_ttl == 64
    assert mac_prof.mss == 1460
    assert mac_prof.window_size == 65535
    assert mac_prof.window_scale == 6
    assert mac_prof.options_layout == "mss,nop,ws,nop,nop,ts,sok,eol+1"

    # p0f format validation: ver:ittl:olen:mss:wsize,scale:olayout:quirks:pclass
    sig_win = win_prof.to_p0f_signature()
    sig_mac = mac_prof.to_p0f_signature()
    assert sig_win == "4:128:0:1460:64240,8:mss,nop,ws,nop,nop,sok:df,id+:0"
    assert sig_mac == "4:64:0:1460:65535,6:mss,nop,ws,nop,nop,ts,sok,eol+1:df,id+:0"


def test_gate_b_live_os_socket_tuning() -> None:
    spoofer = OSTCPStackSpoofer()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        res = spoofer.tune_socket(sock, "MacIntel")
        assert res["os_family"] == "MacIntel"
        assert res["target_ttl"] == 64
        assert "observed_ttl" in res
        assert "ttl_applied" in res
        assert "rcvbuf_applied" in res
        assert res["p0f_signature"] == spoofer.get_profile("MacIntel").to_p0f_signature()
    finally:
        sock.close()


def test_gate_c_user_agent_layer4_ttl_coherence_verification() -> None:
    spoofer = OSTCPStackSpoofer()
    # Windows checks
    assert spoofer.verify_ua_ttl_coherence("Mozilla/5.0 (Windows NT 10.0; Win64; x64)", 128) is True
    assert spoofer.verify_ua_ttl_coherence("Mozilla/5.0 (Windows NT 10.0; Win64; x64)", 100) is True
    assert spoofer.verify_ua_ttl_coherence("Mozilla/5.0 (Windows NT 10.0; Win64; x64)", 65) is True
    assert spoofer.verify_ua_ttl_coherence("Mozilla/5.0 (Windows NT 10.0; Win64; x64)", 64) is False
    assert spoofer.verify_ua_ttl_coherence("Mozilla/5.0 (Windows NT 10.0; Win64; x64)", 32) is False

    # Mac checks
    assert spoofer.verify_ua_ttl_coherence("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 64) is True
    assert spoofer.verify_ua_ttl_coherence("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 48) is True
    assert spoofer.verify_ua_ttl_coherence("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 32) is True
    assert spoofer.verify_ua_ttl_coherence("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 128) is False
    assert spoofer.verify_ua_ttl_coherence("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 16) is False


def test_gate_d_boundary_conditions_and_os_fallback() -> None:
    spoofer = OSTCPStackSpoofer()
    fallback = spoofer.get_profile("Linux_x86_64")
    assert fallback.os_family == "Win32"
    assert fallback.initial_ttl == 128

    empty_fallback = spoofer.get_profile("")
    assert empty_fallback.os_family == "Win32"

    # Other UA patterns (e.g. Linux / Android / custom) pass through without contradiction
    assert spoofer.verify_ua_ttl_coherence("Mozilla/5.0 (X11; Linux x86_64)", 64) is True
    assert spoofer.verify_ua_ttl_coherence("", 128) is True
    assert spoofer.verify_ua_ttl_coherence(None, 64) is True

    # Custom profile with df_flag=False
    custom = TCPStackProfile(
        os_family="Custom",
        initial_ttl=64,
        mss=1400,
        window_size=32768,
        window_scale=4,
        options_layout="mss,nop,ws",
        df_flag=False,
    )
    assert custom.to_p0f_signature() == "4:64:0:1400:32768,4:mss,nop,ws:id-:0"

    # Memory and latency check
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        _ = spoofer.get_profile("Win32").to_p0f_signature()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 150.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
