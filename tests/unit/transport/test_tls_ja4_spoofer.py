"""Locked 5-Gate Verification Suite for TAB 37: TLS JA4 & HTTP/2 Akamai Spoofer."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.transport.tls_ja4_spoofer import TLSJA4AndHTTP2Spoofer


def test_gate_a_functional_happy_path() -> None:
    spoofer = TLSJA4AndHTTP2Spoofer()
    chrome_prof = spoofer.resolve_profile("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0 Safari/537.36")
    assert chrome_prof.impersonate_target == "chrome124"
    assert chrome_prof.ja4_fingerprint.startswith("t13d1516h2_")
    assert chrome_prof.pseudo_header_order == (":method", ":authority", ":scheme", ":path")


def test_gate_b_edge_case_and_adversarial() -> None:
    spoofer = TLSJA4AndHTTP2Spoofer()
    safari_prof = spoofer.resolve_profile("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4) Version/17.4 Safari/605.1.15")
    assert safari_prof.impersonate_target == "safari17"
    assert safari_prof.pseudo_header_order == (":method", ":scheme", ":path", ":authority")
    assert safari_prof.ja4_fingerprint != spoofer.resolve_profile("Chrome/124").ja4_fingerprint


def test_gate_c_sota_mathematical_invariant() -> None:
    ciphers_clean = [0x1301, 0x1302, 0x1303]
    ciphers_with_grease = [0x0A0A, 0x1303, 0x1301, 0xFAFA, 0x1302]
    exts = [0x0000, 0x0010, 0x0017, 0x0033]
    sigs = [0x0403, 0x0804]
    j1 = TLSJA4AndHTTP2Spoofer.compute_ja4(ciphers_clean, exts, sigs)
    j2 = TLSJA4AndHTTP2Spoofer.compute_ja4(ciphers_with_grease, [0x2A2A] + exts, sigs)
    assert j1 == j2
    parts = j1.split("_")
    assert len(parts) == 3 and len(parts[1]) == 12 and len(parts[2]) == 12


def test_gate_d_latency_and_memory_leak_guard() -> None:
    spoofer = TLSJA4AndHTTP2Spoofer()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        spoofer.resolve_profile("Mozilla/5.0 Chrome/124.0.0.0")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

