"""Locked 5-Gate Verification Suite for TAB 113: IETF RFC 8484 DNS-over-HTTPS (DoH) Wireformat Resolver."""

from __future__ import annotations





from pathlib import Path

import time

import tracemalloc

import pytest





from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.stealth.dns_doh_resolver import (

    QTYPE_A,

    QTYPE_HTTPS,

    RFC8484DoHResolver,

)









def test_rfc8484_doh_wireformat_encoding_and_a_record_parsing() -> None:

    """Verbatim Section 7 canonical test function."""

    resolver = RFC8484DoHResolver()

    pkt = resolver.build_doh_query("example.com", qtype=QTYPE_A)

    assert pkt.doh_get_url.startswith("https://cloudflare-dns.com/dns-query?dns=")

    assert "=" not in pkt.doh_get_url.split("?dns=")[1]





    resp_wire = resolver.build_minimal_a_response(pkt.wire_bytes, "93.184.216.34", ttl=120)

    ips = resolver.parse_a_records_from_response(resp_wire)

    assert ips == ["93.184.216.34"]









def test_gate_a_canonical_section_7_verification() -> None:

    resolver = RFC8484DoHResolver()

    pkt = resolver.build_doh_query("example.com", qtype=QTYPE_A)

    assert pkt.doh_get_url.startswith("https://cloudflare-dns.com/dns-query?dns=")

    resp_wire = resolver.build_minimal_a_response(pkt.wire_bytes, "93.184.216.34", ttl=120)

    assert resolver.parse_a_records_from_response(resp_wire) == ["93.184.216.34"]









def test_gate_b_invalid_domains_and_truncated_packets() -> None:

    resolver = RFC8484DoHResolver()

    with pytest.raises(ValueError, match="Empty domain"):

        resolver.encode_qname("   .  ")

    with pytest.raises(ValueError, match="exceeds 63 bytes"):

        resolver.encode_qname("a" * 64 + ".com")

    with pytest.raises(ValueError, match="too short"):

        resolver.parse_a_records_from_response(b"\x00\x01\x02")









def test_gate_c_rfc8484_zero_txid_and_qtype_invariants() -> None:

    resolver = RFC8484DoHResolver()

    pkt = resolver.build_doh_query("api.cortexa.io", qtype=QTYPE_HTTPS)

    assert pkt.wire_bytes[:2] == b"\x00\x00"

    assert pkt.qtype == QTYPE_HTTPS









def test_gate_d_latency_and_memory_leak_guard() -> None:

    resolver = RFC8484DoHResolver()

    tracemalloc.start()

    t0 = time.perf_counter()

    for _ in range(400):

        q = resolver.build_doh_query("stealth.example.org")

        r = resolver.build_minimal_a_response(q.wire_bytes, "1.1.1.1")

        _ = resolver.parse_a_records_from_response(r)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    _, peak_bytes = tracemalloc.get_traced_memory()

    tracemalloc.stop()

    assert elapsed_ms < 200.0

    assert peak_bytes < 524_288









def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_directory(check_stubs=True)

    assert report["passed"] is True, f"AST/DAG violation: {report}"
