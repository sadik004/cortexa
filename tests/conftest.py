"""Pytest session-level setup and performance cache warmup."""
from __future__ import annotations

from pathlib import Path
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate


@pytest.fixture(autouse=True, scope="session")
def _warmup_arch_gate() -> None:
    root = Path("E:/Cortexa/src/cortexa")
    if root.exists():
        gate = ArchitectureAndAntiGamingGate(root)
        gate.audit_directory(check_stubs=True)

