"""Locked 5-Gate Verification Suite for TAB 74: Prometheus OpenMetrics & W3C OpenTelemetry Tracer."""
from pathlib import Path
import re
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.infra.telemetry import PrometheusAndOTelRegistry


def test_gate_a_functional_happy_path() -> None:
    reg = PrometheusAndOTelRegistry()
    sp = reg.start_span("scrape_page")
    assert re.match(r"^00-[0-9a-f]{32}-[0-9a-f]{16}-01$", sp.traceparent)
    reg.end_span(sp.span_id, success=True)
    assert reg.counters["requests_total"] == 1
    assert reg.get_error_rate() == 0.0


def test_gate_b_edge_case_and_adversarial() -> None:
    reg = PrometheusAndOTelRegistry()
    assert reg.get_error_rate() == 0.0
    for _ in range(8):
        reg.record_outcome(success=True, duration_ms=12.0)
    for _ in range(2):
        reg.record_outcome(success=False, duration_ms=50.0)
    assert reg.get_error_rate() == 0.2


def test_gate_c_sota_mathematical_invariant() -> None:
    reg = PrometheusAndOTelRegistry()
    reg.record_outcome(success=True)
    reg.record_outcome(success=False)
    prom = reg.render_prometheus_text()
    assert "# TYPE cortexa_requests_total counter" in prom
    assert "cortexa_requests_total 2" in prom
    assert "cortexa_error_rate 0.5" in prom


def test_gate_d_latency_and_memory_leak_guard() -> None:
    reg = PrometheusAndOTelRegistry()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(400):
        sp = reg.start_span("op")
        reg.end_span(sp.span_id, success=True)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

