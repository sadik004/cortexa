"""Locked 5-Gate Verification Suite for TAB 73: HMAC-SHA256 Signed Webhook Sink."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.infra.webhook_sink import HMACSignedWebhookSink


def test_gate_a_functional_happy_path() -> None:
    sink = HMACSignedWebhookSink("https://hooks.n8n.cloud/webhook/1", signing_secret="top_secret")
    env = sink.send({"company": "Apex Agency", "email": "hi@apex.io"})
    assert env["status_code"] == 200
    hdrs = env["headers"]
    assert hdrs["X-Cortexa-Signature-256"].startswith("sha256=")
    assert sink.verify_signature(env["body"], hdrs["X-Cortexa-Timestamp"], hdrs["X-Cortexa-Signature-256"]) is True


def test_gate_b_edge_case_and_adversarial() -> None:
    sink = HMACSignedWebhookSink("https://hooks.make.com/1", signing_secret="top_secret")
    env = sink.build_signed_envelope({"amount": 500}, timestamp=1700000000)
    assert sink.verify_signature(env["body"] + "tampered", "1700000000", env["headers"]["X-Cortexa-Signature-256"]) is False
    assert sink.verify_signature(env["body"], "1700000999", env["headers"]["X-Cortexa-Signature-256"]) is False


def test_gate_c_sota_mathematical_invariant() -> None:
    sink = HMACSignedWebhookSink("https://hooks.gohighlevel.com/1", signing_secret="k")
    e1 = sink.build_signed_envelope({"b": 2, "a": 1}, timestamp=1700000000)
    e2 = sink.build_signed_envelope({"a": 1, "b": 2}, timestamp=1700000000)
    assert e1["headers"]["Idempotency-Key"] == e2["headers"]["Idempotency-Key"]
    assert e1["headers"]["X-Cortexa-Signature-256"] == e2["headers"]["X-Cortexa-Signature-256"]


def test_gate_d_latency_and_memory_leak_guard() -> None:
    sink = HMACSignedWebhookSink("https://hooks.n8n.cloud/1", signing_secret="sec")
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(400):
        sink.build_signed_envelope({"id": i, "url": "https://a.io"}, timestamp=1700000000)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
