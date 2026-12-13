"""Locked 5-Gate Verification Suite for TAB 52: Boilerplate, Honeypot & Fit-Markdown Distiller."""
from pathlib import Path
import time
import tracemalloc


from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.distill.fit_markdown import FitMarkdownDistiller




HTML_DOC = """
<html>
<body>
  <nav>Menu 1 | Menu 2 | Login</nav>
  <div style="display: none" class="honeypot-trap">BOT_TRAP_SECRET_DO_NOT_READ</div>
  <span aria-hidden="true">INVISIBLE_ARIA_TRAP</span>
  <article>
    <h1>Enterprise Cloud Benchmarks</h1>
    <p>Real throughput results verified across 10 regions.</p>
    <table>
      <tr><th>Tier</th><th>Latency</th></tr>
      <tr><td>Tier 1 HTTP</td><td>12ms</td></tr>
    </table>
  </article>
  <footer>Copyright 2026</footer>
</body>
</html>
"""




def test_gate_a_functional_happy_path() -> None:
    distiller = FitMarkdownDistiller()
    res = distiller.distill(HTML_DOC)
    assert "# Enterprise Cloud Benchmarks" in res.fit_markdown
    assert "| Tier 1 HTTP | 12ms |" in res.fit_markdown
    assert res.tables_extracted == 1
    assert res.honeypots_stripped == 2




def test_gate_b_edge_case_and_adversarial() -> None:
    distiller = FitMarkdownDistiller()
    res = distiller.distill(HTML_DOC)
    assert "BOT_TRAP_SECRET_DO_NOT_READ" not in res.fit_markdown
    assert "BOT_TRAP_SECRET_DO_NOT_READ" not in res.raw_markdown
    assert "INVISIBLE_ARIA_TRAP" not in res.fit_markdown
    assert "Menu 1" not in res.fit_markdown
    assert "Copyright 2026" not in res.fit_markdown




def test_gate_c_sota_mathematical_invariant() -> None:
    distiller = FitMarkdownDistiller()
    res = distiller.distill(HTML_DOC)
    assert 0.0 < res.fit_char_count < res.raw_char_count
    assert res.token_reduction_pct > 45.0




def test_gate_d_latency_and_memory_leak_guard() -> None:
    distiller = FitMarkdownDistiller()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(300):
        distiller.distill(HTML_DOC)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 600.0
    assert peak_bytes < 1_048_576




def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
