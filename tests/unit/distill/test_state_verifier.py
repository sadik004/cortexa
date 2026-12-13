"""Locked 5-Gate Verification Suite for TAB 57: CSR Rendering Drift & State Transition Verifier."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.distill.state_verifier import CSRRenderingAndStateVerifier


def test_gate_a_functional_happy_path() -> None:
    v = CSRRenderingAndStateVerifier(drift_threshold=0.35)
    csr_heavy = v.audit_rendering_drift("<div id='app'>Loading...</div>", "<div id='app'><h1>Catalog</h1><p>Full CSR hydrated product grid with 200 items.</p></div>")
    assert csr_heavy["requires_browser_tier"] is True
    assert csr_heavy["recommended_tier"] == "TIER_3_BROWSER"

    ssr_complete = v.audit_rendering_drift("<article>Full SSR article content</article>", "<article>Full SSR article content</article>")
    assert ssr_complete["requires_browser_tier"] is False
    assert ssr_complete["recommended_tier"] == "TIER_1_OR_2_HTTP"


def test_gate_b_edge_case_and_adversarial() -> None:
    v = CSRRenderingAndStateVerifier()
    same = v.verify_state_transition({"url": "https://a.io", "text": "Login"}, {"url": "https://a.io", "text": "Login"})
    assert same["verified"] is False and same["state_changed"] is False


def test_gate_c_sota_mathematical_invariant() -> None:
    v = CSRRenderingAndStateVerifier()
    trans = v.verify_state_transition(
        {"url": "https://a.io/login", "text": "Sign In"},
        {"url": "https://a.io/dashboard", "text": "Welcome Moynul"},
        expected_url_contains="/dashboard",
        expected_text_contains="Welcome",
    )
    assert trans["verified"] is True
    assert trans["state_changed"] is True


def test_gate_d_latency_and_memory_leak_guard() -> None:
    v = CSRRenderingAndStateVerifier()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(400):
        v.audit_rendering_drift("<div>A</div>", "<div>A B C D E F G</div>")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 200.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

