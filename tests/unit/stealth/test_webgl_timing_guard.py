"""Locked 5-Gate Verification Suite for TAB 98: WebGL Timing, GLSL Precision & V8 Heap Guard."""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.webgl_timing_guard import WebGLTimingAndHeapGuard


def test_webgl_timing_and_v8_heap_invariants() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 11 specification document."""
    guard = WebGLTimingAndHeapGuard(seed=1337, base_heap_mb=64)
    s1 = guard.sample_mulberry32(4)
    s2 = guard.sample_mulberry32(4)
    assert s1 == s2
    assert all(0.0 <= x < 1.0 for x in s1)

    heap = guard.compute_heap_snapshot(step=2)
    assert heap["usedJSHeapSize"] < heap["totalJSHeapSize"] < heap["jsHeapSizeLimit"]
    assert heap["jsHeapSizeLimit"] == 4_294_705_152

    js = guard.build_injection_script()
    assert "getShaderPrecisionFormat" in js
    assert "jsHeapSizeLimit" in js
    assert "0x6D2B79F5" in js


def test_gate_a_mulberry32_prng_parity_and_determinism() -> None:
    guard = WebGLTimingAndHeapGuard(seed=42069, base_heap_mb=32)
    samples = guard.sample_mulberry32(10)
    assert len(samples) == 10
    # Determinism across identical runs
    assert samples == guard.sample_mulberry32(10)
    # Range invariant [0.0, 1.0)
    for s in samples:
        assert isinstance(s, float)
        assert 0.0 <= s < 1.0

    # Test distinct seeds yield distinct PRNG streams
    guard2 = WebGLTimingAndHeapGuard(seed=99999, base_heap_mb=32)
    assert guard2.sample_mulberry32(10) != samples


def test_gate_b_glsl_precision_injection_invariants() -> None:
    guard = WebGLTimingAndHeapGuard(seed=777)
    js = guard.build_injection_script()

    # GLSL ES 3.0 HIGH_FLOAT invariants
    assert "rangeMin: 127" in js
    assert "rangeMax: 127" in js
    assert "precision: 23" in js
    assert "window.WebGLRenderingContext" in js
    assert "window.WebGL2RenderingContext" in js
    assert "Math.imul" in js


def test_gate_c_v8_performance_memory_bounds() -> None:
    guard = WebGLTimingAndHeapGuard(seed=1234, base_heap_mb=48)
    for step in range(5):
        snap = guard.compute_heap_snapshot(step=step)
        assert snap["jsHeapSizeLimit"] == 4_294_705_152
        assert snap["usedJSHeapSize"] >= 48 * 1024 * 1024
        assert snap["totalJSHeapSize"] == snap["usedJSHeapSize"] + 16_777_216
        assert snap["usedJSHeapSize"] < snap["totalJSHeapSize"] < snap["jsHeapSizeLimit"]


def test_gate_d_boundary_and_zero_seed_normalization() -> None:
    # Zero seed must normalize to 1 to prevent PRNG degeneration
    guard_zero = WebGLTimingAndHeapGuard(seed=0, base_heap_mb=5)
    assert guard_zero.seed == 1
    # Base heap < 16 MB normalized to 16 MB
    assert guard_zero.base_heap_bytes == 16 * 1024 * 1024

    # Negative seed
    guard_neg = WebGLTimingAndHeapGuard(seed=-100)
    assert guard_neg.seed == 1

    # sample_mulberry32 with count <= 0 clamped to 1
    samples = guard_zero.sample_mulberry32(0)
    assert len(samples) == 1

    # Memory and latency check
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        _ = guard_zero.sample_mulberry32(5)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 150.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
