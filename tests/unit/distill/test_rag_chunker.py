"""Locked 5-Gate Verification Suite for TAB 58: DataMan Quality Sampler & Hierarchical RAG Chunker."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.distill.rag_chunker import HierarchicalRAGChunker, dataman_sampling_probabilities

SAMPLE_MD = """
# Cortexa Manual

## Stealth Layer

Canvas and WebGL deterministic noise injection protects browser fingerprints.

## Kinematics Layer

Sigma-Lognormal velocity profiles and Weibull keystroke dynamics model human motor control.
"""


def test_gate_a_functional_happy_path() -> None:
    chunker = HierarchicalRAGChunker(max_tokens=30)
    chunks = chunker.chunk_markdown("https://cortexa.io/docs", SAMPLE_MD)
    assert len(chunks) == 2
    assert chunks[0].heading_breadcrumb == "Cortexa Manual > Stealth Layer"
    assert "[Cortexa Manual > Stealth Layer]" in chunks[0].content
    assert chunks[1].heading_breadcrumb == "Cortexa Manual > Kinematics Layer"


def test_gate_b_edge_case_and_adversarial() -> None:
    chunker = HierarchicalRAGChunker(max_tokens=20)
    assert chunker.chunk_markdown("https://a.io", "   ") == []
    assert dataman_sampling_probabilities([]) == []


def test_gate_c_sota_mathematical_invariant() -> None:
    probs = dataman_sampling_probabilities([0.9, 0.9, 0.9], domains=["a.com", "a.com", "rare.org"], temperature=0.5)
    assert abs(sum(probs) - 1.0) < 1e-4
    assert probs[2] > probs[0]


def test_gate_d_latency_and_memory_leak_guard() -> None:
    chunker = HierarchicalRAGChunker(max_tokens=40)
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(300):
        chunker.chunk_markdown("https://cortexa.io/docs", SAMPLE_MD)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

