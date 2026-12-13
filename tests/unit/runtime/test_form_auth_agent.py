"""Locked 5-Gate Verification Suite for TAB 104: Autonomous Multi-Step Login & RFC 6238 TOTP 2FA Generator."""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.runtime.form_auth_agent import CognitiveFormAuthAgent


def test_rfc6238_totp_test_vector_and_csrf_extraction() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 11 specification document."""
    agent = CognitiveFormAuthAgent()
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert agent.generate_totp(secret, timestamp=59, digits=8) == "94287082"
    assert agent.generate_totp(secret, timestamp=59, digits=6) == "287082"

    html = (
        '<form><input type="hidden" name="csrf_token" value="tok_9988">'
        '<input type="hidden" name="session_state" value="st_1"></form>'
    )
    payload = agent.build_authenticated_form_payload(
        html,
        username_field="email",
        username="user@example.com",
        password_field="pass",
        password="secret123",
        totp_field="otp_code",
        totp_secret=secret,
        timestamp=59,
    )
    assert payload["csrf_token"] == "tok_9988"
    assert payload["session_state"] == "st_1"
    assert payload["otp_code"] == "287082"


def test_gate_a_rfc6238_appendix_b_vectors_and_padding_normalization() -> None:
    agent = CognitiveFormAuthAgent()
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"

    # RFC 6238 Appendix B test vectors (SHA-1 mode)
    # T = 1111111109 (approx 2005) -> TOTP = 07081804 (8 digits), 081804 (6 digits)
    assert agent.generate_totp(secret, timestamp=1111111109, digits=8) == "07081804"
    assert agent.generate_totp(secret, timestamp=1111111109, digits=6) == "081804"

    # Lowercase and whitespace normalization
    messy_secret = "  gezd gnbv gy3t qojq gezd gnbv gy3t qojq  "
    assert agent.generate_totp(messy_secret, timestamp=59, digits=6) == "287082"


def test_gate_b_csrf_extraction_edge_cases_and_missing_attributes() -> None:
    agent = CognitiveFormAuthAgent()

    # Empty html
    assert agent.extract_hidden_csrf_fields("") == {}
    assert agent.extract_hidden_csrf_fields(None) == {}

    # Malformed inputs without name or value
    html = """
    <form>
        <input type="text" name="visible_field" value="test">
        <input type="hidden" name="valid_token" value="sec_abc123">
        <input type="hidden" value="no_name">
        <input type='HIDDEN' name='quote_mix' value='single_val'>
        <input type="hidden" name="empty_val" value="">
    </form>
    """
    fields = agent.extract_hidden_csrf_fields(html)
    assert fields["valid_token"] == "sec_abc123"
    assert fields["quote_mix"] == "single_val"
    assert fields["empty_val"] == ""
    assert "visible_field" not in fields


def test_gate_c_multi_step_payload_synthesis() -> None:
    agent = CognitiveFormAuthAgent()
    html = '<input type="hidden" name="__VIEWSTATE" value="vs_data">'

    # Payload without TOTP
    p1 = agent.build_authenticated_form_payload(
        html,
        username_field="user",
        username="admin",
        password_field="pwd",
        password="p@ss",
    )
    assert p1["__VIEWSTATE"] == "vs_data"
    assert p1["user"] == "admin"
    assert p1["pwd"] == "p@ss"
    assert "totp" not in p1


def test_gate_d_totp_generation_throughput_and_zero_memory_leak() -> None:
    agent = CognitiveFormAuthAgent()
    secret = "JBSWY3DPEHPK3PXP"

    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(500):
        _ = agent.generate_totp(secret, timestamp=1000 + (i * 30))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert elapsed_ms < 150.0
    assert peak_bytes < 524_288


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
