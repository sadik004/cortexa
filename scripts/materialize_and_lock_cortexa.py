"""Deterministic Spec-to-Disk Extractor, AST Scanner & Cryptographic SHA-256 Test Locker CLI."""
from __future__ import annotations

from pathlib import Path
import sys

root = Path(__file__).resolve().parent.parent
src_dir = root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cortexa.core.spec_materializer import (
    CortexaSpecMaterializerAndLocker,
    IntegrityAuditReport,
    MaterializationReport,
)


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    locker = CortexaSpecMaterializerAndLocker(root)
    report = locker.verify_integrity()
    if report.passed:
        print("[PASS] Test integrity and AST anti-gaming verified.")
        return 0
    print(f"[FAIL] Integrity violations found ({len(report.violations)}):")
    for v in report.violations:
        print(f"  - {v}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
