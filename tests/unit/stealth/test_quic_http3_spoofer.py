"""Locked 5-Gate Verification Suite for TAB 112: IETF RFC 9000 QUIC & HTTP/3 Fingerprint Spoofer."""

from __future__ import annotations





from pathlib import Path

import time

import tracemalloc





from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.stealth.quic_http3_spoofer import (

    QUICHTTP3Spoofer,

    QUICTransportProfile,

)









def test_quic_http3_grease_formula_and_proxy_udp_leak_guard() -> None:

    """Verbatim Section 7 canonical test function."""

    spoofer = QUICHTTP3Spoofer()

    prof = spoofer.build_chrome_quic_profile(grease_index=12)

    assert spoofer.is_valid_quic_grease_id(prof.grease_param_id) is True

    assert spoofer.is_valid_quic_grease_id(100) is False

    assert prof.initial_max_data == 15_728_640





    assert spoofer.get_chromium_quic_flags("http://proxy.example.com:8080") == ["--disable-quic"]

    assert spoofer.get_chromium_quic_flags(None) == ["--enable-quic", "--quic-version=h3"]









def test_gate_a_canonical_section_7_verification() -> None:

    spoofer = QUICHTTP3Spoofer()

    prof = spoofer.build_chrome_quic_profile(grease_index=12)

    assert spoofer.is_valid_quic_grease_id(prof.grease_param_id) is True

    assert spoofer.is_valid_quic_grease_id(100) is False

    assert spoofer.get_chromium_quic_flags("http://proxy.example.com:8080") == ["--disable-quic"]

    assert spoofer.get_chromium_quic_flags(None) == ["--enable-quic", "--quic-version=h3"]









def test_gate_b_proxy_schemes_and_transport_serialization() -> None:

    spoofer = QUICHTTP3Spoofer()

    for scheme in ["http://1.2.3.4:80", "https://p.io:443", "socks5://127.0.0.1:9050"]:

        assert spoofer.should_disable_quic_for_proxy(scheme) is True

        assert spoofer.get_chromium_quic_flags(scheme) == ["--disable-quic"]

    assert spoofer.should_disable_quic_for_proxy("") is False





    prof = spoofer.build_chrome_quic_profile(grease_index=3)

    d = spoofer.to_transport_dict(prof)

    assert d["max_udp_payload_size"] == 1472

    assert f"grease_{27 + 31 * 3}" in d









def test_gate_c_rfc9000_grease_arithmetic_invariant() -> None:

    spoofer = QUICHTTP3Spoofer()

    for idx in range(25):

        p = spoofer.build_chrome_quic_profile(grease_index=idx)

        assert isinstance(p, QUICTransportProfile)

        assert spoofer.is_valid_quic_grease_id(p.grease_param_id) is True

        assert spoofer.is_valid_quic_grease_id(p.grease_param_id + 1) is False









def test_gate_d_latency_and_memory_leak_guard() -> None:

    spoofer = QUICHTTP3Spoofer()

    tracemalloc.start()

    t0 = time.perf_counter()

    for i in range(500):

        prof = spoofer.build_chrome_quic_profile(i % 20)

        _ = spoofer.to_transport_dict(prof)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    _, peak_bytes = tracemalloc.get_traced_memory()

    tracemalloc.stop()

    assert elapsed_ms < 150.0

    assert peak_bytes < 524_288









def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_directory(check_stubs=True)

    assert report["passed"] is True, f"AST/DAG violation: {report}"
