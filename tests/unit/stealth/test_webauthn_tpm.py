"""Locked 5-Gate Verification Suite for TAB 89: Dual-Mode WebAuthn FIDO2 Virtual Authenticator."""
import hashlib
from pathlib import Path
import struct
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.webauthn_tpm import VirtualTPMWebAuthnProvider


def test_webauthn_tpm_assertion_binary_layout() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 10 specification document."""
    tpm = VirtualTPMWebAuthnProvider()
    cdp_opts = tpm.build_cdp_authenticator_options()
    assert cdp_opts["options"]["protocol"] == "ctap2"
    assert cdp_opts["options"]["isUserVerified"] is True

    bundle1 = tpm.generate_assertion(
        rp_id="login.example.com",
        origin="https://login.example.com",
        challenge=b"random_challenge_bytes_123456",
    )
    bundle2 = tpm.generate_assertion(
        rp_id="login.example.com",
        origin="https://login.example.com",
        challenge=b"random_challenge_bytes_123456",
    )
    assert len(bundle1.authenticator_data) == 37
    expected_rp_hash = hashlib.sha256(b"login.example.com").digest()
    assert bundle1.authenticator_data[:32] == expected_rp_hash
    flags, count1 = struct.unpack(">BI", bundle1.authenticator_data[32:37])
    assert flags == 0x05
    assert count1 == 1
    assert bundle2.sign_count == 2


def test_gate_a_functional_happy_path() -> None:
    tpm = VirtualTPMWebAuthnProvider()
    cdp_opts = tpm.build_cdp_authenticator_options()
    assert cdp_opts["options"]["protocol"] == "ctap2"
    assert cdp_opts["options"]["isUserVerified"] is True

    bundle1 = tpm.generate_assertion(
        rp_id="login.example.com",
        origin="https://login.example.com",
        challenge=b"random_challenge_bytes_123456",
    )
    bundle2 = tpm.generate_assertion(
        rp_id="login.example.com",
        origin="https://login.example.com",
        challenge=b"random_challenge_bytes_123456",
    )
    assert len(bundle1.authenticator_data) == 37
    expected_rp_hash = hashlib.sha256(b"login.example.com").digest()
    assert bundle1.authenticator_data[:32] == expected_rp_hash
    flags, count1 = struct.unpack(">BI", bundle1.authenticator_data[32:37])
    assert flags == 0x05
    assert count1 == 1
    assert bundle2.sign_count == 2


def test_gate_b_edge_case_and_adversarial() -> None:
    tpm = VirtualTPMWebAuthnProvider()
    # Different challenges and origins produce distinct signatures and client_data
    b1 = tpm.generate_assertion("auth.acme.com", "https://auth.acme.com", b"chal_1")
    b2 = tpm.generate_assertion("auth.acme.com", "https://auth.acme.com", b"chal_2")
    assert b1.signature != b2.signature
    assert b1.client_data_json_b64 != b2.client_data_json_b64
    assert b2.sign_count == b1.sign_count + 1

    # Empty challenge handling
    b_empty = tpm.generate_assertion("test.com", "https://test.com", b"")
    assert len(b_empty.authenticator_data) == 37


def test_gate_c_sota_mathematical_invariant() -> None:
    tpm = VirtualTPMWebAuthnProvider(tpm_secret=b"fixed-test-secret-32-bytes-long!")
    rp_id = "secure.fintech.corp"
    for i in range(1, 10):
        b = tpm.generate_assertion(rp_id, "https://secure.fintech.corp", b"deterministic_challenge")
        assert b.sign_count == i
        assert len(b.authenticator_data) == 37
        # Ensure big-endian sign count matches exactly
        _, count = struct.unpack(">BI", b.authenticator_data[32:37])
        assert count == i


def test_gate_d_latency_and_memory_leak_guard() -> None:
    tpm = VirtualTPMWebAuthnProvider()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        tpm.generate_assertion("benchmark.org", "https://benchmark.org", b"speed_challenge")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

