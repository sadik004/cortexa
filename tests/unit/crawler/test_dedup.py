"""Locked 5-Gate Verification Suite for TAB 59: RFC 3986 URL Canonicalizer & 64-Bit SimHash Deduplicator."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.crawler.dedup import SimHashDeduplicator, canonicalize_url, compute_simhash_64, hamming_distance_64


def test_gate_a_functional_happy_path() -> None:
    c1 = canonicalize_url("HTTPS://Example.COM:443/catalog//item/?utm_source=x&b=2&a=1#frag")
    c2 = canonicalize_url("https://example.com/catalog/item?a=1&b=2&fbclid=999")
    assert c1 == "https://example.com/catalog/item?a=1&b=2"
    assert c1 == c2


def test_gate_b_edge_case_and_adversarial() -> None:
    dedup = SimHashDeduplicator(max_hamming_distance=3)
    assert canonicalize_url("") == ""
    assert compute_simhash_64("   ") == 0
    seen1, _ = dedup.mark_url_seen("https://a.io/p?utm_medium=cpc")
    seen2, _ = dedup.mark_url_seen("https://a.io/p/")
    assert seen1 is False and seen2 is True


def test_gate_c_sota_mathematical_invariant() -> None:
    dedup = SimHashDeduplicator(max_hamming_distance=5)
    base_txt = " ".join(f"word{i}" for i in range(40))
    near_txt = " ".join([f"word{i}" for i in range(39)] + ["modified39"])
    far_txt = " ".join(f"different{i}" for i in range(40))

    dup1, h1, _, _ = dedup.check_and_add_content(base_txt, url="https://a.io/1")
    dup2, h2, dist12, matched = dedup.check_and_add_content(near_txt, url="https://a.io/2")
    dup3, h3, dist13, _ = dedup.check_and_add_content(far_txt, url="https://a.io/3")

    assert dup1 is False
    assert dup2 is True and matched == "https://a.io/1"
    assert dist12 == hamming_distance_64(h1, h2) <= 5
    assert dup3 is False and dist13 > 10


def test_gate_d_latency_and_memory_leak_guard() -> None:
    dedup = SimHashDeduplicator()
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(300):
        canonicalize_url(f"https://shop.io/p/{i}?utm_source=test&z=1&a=2")
        dedup.check_and_add_content(f"Unique product description number {i} with distinct specs", f"https://shop.io/p/{i}")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 1000.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

