"""Locked 5-Gate Verification Suite for TAB 84: Unified CLI Entrypoint & Dispatcher."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.gateways.cli import CortexaCLIDispatcher


def test_gate_a_functional_happy_path() -> None:
    cli = CortexaCLIDispatcher()
    code, out = cli.run_args(["doctor"])
    assert code == 0 and out["status"] == "healthy"

    code_h, out_h = cli.run_args(["hunt-clients", "--job-text", "Need Cloudflare bypass on https://a.io for n8n $800"])
    assert code_h == 0
    assert out_h["target_url"] == "https://a.io"
    assert "cloudflare" in out_h["detected_signals"]


def test_gate_b_edge_case_and_adversarial() -> None:
    cli = CortexaCLIDispatcher()
    code, out = cli.run_args(["scrape", "--url", "https://a.io/p?utm_source=x", "--html", "<article><h1>Title</h1><p>Valid long body text with plenty of natural language variety.</p></article>"])
    assert code == 0
    assert out["url"] == "https://a.io/p"


def test_gate_c_sota_mathematical_invariant() -> None:
    cli = CortexaCLIDispatcher()
    code, rep = cli.run_args(["audit-arch", "--root", "src/cortexa"])
    assert code == 0 and rep["passed"] is True


def test_gate_d_latency_and_memory_leak_guard() -> None:
    cli = CortexaCLIDispatcher()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(250):
        cli.run_args(["doctor"])
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

