"""Locked 5-Gate Verification Suite for TAB 111: Native SHA-256 Proof-of-Work Challenge Solver."""

from __future__ import annotations





import hashlib

from pathlib import Path

import time

import tracemalloc

import pytest





from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.stealth.pow_challenge_solver import (

    NativePoWChallengeSolver,

    PoWSolution,

)









def test_native_pow_challenge_solver_finds_valid_sha256_nonce() -> None:

    """Verbatim Section 7 canonical test function."""

    solver = NativePoWChallengeSolver()

    sol = solver.solve_leading_zero_bits("kasada_challenge_seed_2026:", difficulty_bits=12)

    assert sol.digest_hex.startswith("000")

    recomputed = hashlib.sha256(f"kasada_challenge_seed_2026:{sol.nonce}".encode("utf-8")).hexdigest()

    assert recomputed == sol.digest_hex









def test_gate_a_canonical_section_7_verification() -> None:

    solver = NativePoWChallengeSolver()

    sol = solver.solve_leading_zero_bits("kasada_challenge_seed_2026:", difficulty_bits=12)

    assert sol.digest_hex.startswith("000")

    recomputed = hashlib.sha256(f"kasada_challenge_seed_2026:{sol.nonce}".encode("utf-8")).hexdigest()

    assert recomputed == sol.digest_hex









def test_gate_b_zero_difficulty_and_exhaustion_guard() -> None:

    solver = NativePoWChallengeSolver()

    sol0 = solver.solve_leading_zero_bits("anubis_seed:", difficulty_bits=0)

    assert sol0.nonce == 0

    assert isinstance(sol0, PoWSolution)





    with pytest.raises(RuntimeError, match="PoW nonce not found"):

        solver.solve_leading_zero_bits("impossible_seed:", difficulty_bits=32, max_iterations=5)









def test_gate_c_bitwise_difficulty_verification_invariant() -> None:

    solver = NativePoWChallengeSolver()

    sol = solver.solve_leading_zero_bits("altcha_challenge_v1:", difficulty_bits=10)

    raw_bytes = bytes.fromhex(sol.digest_hex)

    assert solver.verify_leading_zero_bits(raw_bytes, 10) is True









def test_gate_d_latency_and_memory_leak_guard() -> None:

    solver = NativePoWChallengeSolver()

    tracemalloc.start()

    t0 = time.perf_counter()

    for i in range(25):

        _ = solver.solve_leading_zero_bits(f"seed_{i}:", difficulty_bits=8)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    _, peak_bytes = tracemalloc.get_traced_memory()

    tracemalloc.stop()

    assert elapsed_ms < 500.0

    assert peak_bytes < 524_288









def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_directory(check_stubs=True)

    assert report["passed"] is True, f"AST/DAG violation: {report}"
