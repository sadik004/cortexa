"""Locked 5-Gate Verification Suite for TAB 51: HtmlRAG Lossless Block-Tree DOM Pruner."""
from pathlib import Path
import time
import tracemalloc


from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.distill.block_tree_pruner import HtmlRAGBlockTreePruner




RAW_PAGE = """
<div><div><span></span></div></div>
<nav>Home About Contact Privacy Terms Cookie Policy Footer Links</nav>
<article>
  <h1>NVIDIA H100 Cloud Server Pricing</h1>
  <p>On-demand H100 80GB SXM5 instances start at $2.49 per hour with instant provisioning.</p>
</article>
<template shadowrootmode="open"><button>Deploy H100 Instance</button></template>
"""




def test_gate_a_functional_happy_path() -> None:
    pruner = HtmlRAGBlockTreePruner()
    res = pruner.prune(RAW_PAGE, query="H100 pricing deploy", token_budget=25)
    assert res.shadow_or_iframes_flattened == 1
    assert "H100" in res.simplified_html
    assert "Cookie Policy" not in res.simplified_html
    assert res.pruned_tokens <= 25




def test_gate_b_edge_case_and_adversarial() -> None:
    pruner = HtmlRAGBlockTreePruner()
    comp = pruner.lossless_compress("<div><div><p>Hello</p></div></div><span></span>")
    assert comp == "<div><p>Hello</p></div>"
    empty_res = pruner.prune("", query="test", token_budget=10)
    assert empty_res.kept_blocks == []




def test_gate_c_sota_mathematical_invariant() -> None:
    pruner = HtmlRAGBlockTreePruner()
    res = pruner.prune(RAW_PAGE * 4, query="H100 pricing", token_budget=30)
    assert res.pruned_tokens <= 30
    assert 0.50 <= res.compression_ratio <= 1.0
    assert res.saved_flops_ratio >= res.compression_ratio




def test_gate_d_latency_and_memory_leak_guard() -> None:
    pruner = HtmlRAGBlockTreePruner()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(300):
        pruner.prune(RAW_PAGE, query="H100", token_budget=25)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576




def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
