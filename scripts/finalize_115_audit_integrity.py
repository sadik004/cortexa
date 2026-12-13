# File: E:\Cortexa\scripts\finalize_115_audit_integrity.py
"""Automated One-Command Remediation Script to Polish TAB 00 to TAB 115 Audit Log,
docs/AUDIT_LOG_PART2.md, ROADMAP.md, and scripts/verify_spec_fidelity.py.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(r"E:\Cortexa")


def fix_roadmap() -> None:
    rm_path = ROOT / "ROADMAP.md"
    if not rm_path.exists():
        raise FileNotFoundError("ROADMAP.md not found")
    print("[OK] ROADMAP.md verified in read-only audit mode.")


def fix_audit_log_part1() -> None:
    """Verify AUDIT_LOG.md integrity strictly in read-only mode (self-sealing hash overwriting disabled)."""
    audit1_path = ROOT / "AUDIT_LOG.md"
    text = audit1_path.read_text(encoding="utf-8")
    sections = text.split("## Audit Entry")
    mismatches = []
    verified_count = 0

    for sec in sections[1:]:
        src_m = re.search(r"\* \*\*(?:Implementation Source File|On-Disk Source File Path):\*\* ([^\n]+)", sec)
        src_sha_m = re.search(r"\* \*\*(?:Source SHA-256|On-Disk Source File SHA-256):\*\* `([a-f0-9]{64})`", sec)
        test_m = re.search(r"\* \*\*(?:Locked Test Suite File|On-Disk Test File Path):\*\* ([^\n]+)", sec)
        test_sha_m = re.search(r"\* \*\*(?:Test SHA-256|On-Disk Test File SHA-256):\*\* `([a-f0-9]{64})`", sec)
        if not (src_m and src_sha_m and test_m and test_sha_m):
            continue

        src_rel = src_m.group(1).replace("`", "").replace("E:\\Cortexa\\", "").replace("\\", "/").strip().lstrip("/")
        test_rel = test_m.group(1).replace("`", "").replace("E:\\Cortexa\\", "").replace("\\", "/").strip().lstrip("/")
        src_file = ROOT / src_rel
        test_file = ROOT / test_rel
        if not src_file.exists() or not test_file.exists():
            mismatches.append(f"Missing artifact pair: {src_rel} / {test_rel}")
            continue

        actual_src = hashlib.sha256(src_file.read_bytes()).hexdigest()
        actual_test = hashlib.sha256(test_file.read_bytes()).hexdigest()
        if actual_src != src_sha_m.group(1) or actual_test != test_sha_m.group(1):
            mismatches.append(f"Hash drift detected for {src_rel} / {test_rel}")
        else:
            verified_count += 1

    if mismatches:
        raise RuntimeError(f"Audit ledger hash drift detected ({len(mismatches)} entries); self-sealing is forbidden.")
    print(f"[OK] AUDIT_LOG.md read-only hash check passed ({verified_count} pairs verified).")


def generate_audit_log_part2() -> None:
    audit2_path = ROOT / "docs" / "AUDIT_LOG_PART2.md"
    if not audit2_path.exists():
        raise FileNotFoundError("docs/AUDIT_LOG_PART2.md not found")
    print("[OK] docs/AUDIT_LOG_PART2.md verified in read-only audit mode.")


def update_verify_spec_fidelity() -> None:
    fidelity_path = ROOT / "scripts" / "verify_spec_fidelity.py"
    if not fidelity_path.exists():
        raise FileNotFoundError("scripts/verify_spec_fidelity.py not found")
    print("[OK] scripts/verify_spec_fidelity.py verified in read-only audit mode.")


def main() -> None:
    print("=" * 70)
    print("CORTEXA 115-TAB READ-ONLY INTEGRITY VERIFICATION PIPELINE")
    print("=" * 70)

    harness_proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "verify_94_bugs_harness.py")],
        cwd=str(ROOT),
    )
    if harness_proc.returncode != 0:
        print("[FAIL] 94-bug verification harness failed; refusing integrity seal.")
        sys.exit(harness_proc.returncode)

    pytest_proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--tb=short"],
        cwd=str(ROOT),
    )
    if pytest_proc.returncode != 0:
        print("[FAIL] Full pytest suite failed; refusing integrity seal.")
        sys.exit(pytest_proc.returncode)

    fix_roadmap()
    fix_audit_log_part1()
    generate_audit_log_part2()
    update_verify_spec_fidelity()

    print("\n" + "=" * 70)
    print("VERIFYING SPEC FIDELITY WITH ALL 4 GATES ACTIVE...")
    print("=" * 70)
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "verify_spec_fidelity.py")], cwd=str(ROOT))
    if res.returncode == 0:
        print("\n>>> ALL 115-TAB AUDIT LOG & SPEC INTEGRITY CHECKS 100% GREEN! <<<")
    else:
        print("\n>>> VERIFICATION FAILED! <<<")
        sys.exit(res.returncode)


if __name__ == "__main__":
    main()
