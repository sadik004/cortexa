# File: E:\Cortexa\tests\test_tab04_exceptions.py
from __future__ import annotations

import time
from pathlib import Path

import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.contracts.exceptions import (
    BehavioralPlaywrightError,
    CortexaError,
    IdempotencyGuard,
    OperationType,
    PoisonedPayloadError,
    ProviderUnavailableError,
    VeilError,
)


def test_gate_a_exception_hierarchy_and_provider_error() -> None:
    err = ProviderUnavailableError("patchright", "patchright", "pip install patchright")
    assert isinstance(err, CortexaError)
    assert isinstance(err, RuntimeError)
    assert "pip install patchright" in str(err)
    assert issubclass(PoisonedPayloadError, CortexaError)
    assert BehavioralPlaywrightError is CortexaError
    assert VeilError is CortexaError


def test_gate_b_idempotency_guard_blocks_duplicate_mutations() -> None:
    guard = IdempotencyGuard()
    assert guard.check_and_record("tx_1001") is True
    assert guard.check_and_record("tx_1001") is False
    with pytest.raises(ValueError):
        guard.check_and_record("   ")


def test_gate_c_retry_semantics_per_rfc9110() -> None:
    guard = IdempotencyGuard()
    assert guard.can_retry(OperationType.NON_IDEMPOTENT, attempt=0) is True
    assert guard.can_retry(OperationType.NON_IDEMPOTENT, attempt=1) is False
    assert guard.can_retry(OperationType.READ_ONLY, attempt=2) is True
    assert guard.can_retry(OperationType.IDEMPOTENT_WRITE, attempt=2) is True
    assert guard.can_retry(OperationType.NON_IDEMPOTENT, attempt=1, explicit_idempotent=True) is True


def test_gate_d_latency_budget() -> None:
    guard = IdempotencyGuard()
    t0 = time.perf_counter()
    for i in range(1000):
        guard.check_and_record(f"req_{i}")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 10.0


def test_gate_e_full_group0_architecture_audit() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report.passed is True, f"Group 0 DAG/AST audit failed: {report.violations}"

