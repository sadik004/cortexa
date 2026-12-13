# File: E:\Cortexa\tests\test_tab16_cdp_weakmap_shield.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.cdp_weakmap_shield import CDPWeakMapShield


def test_gate_a_weakmap_tostring_cloak_present() -> None:
    js = CDPWeakMapShield.build_init_script()
    assert "new WeakMap()" in js
    assert "function toString() { [native code] }" in js
    assert "window.__cortexaRegisterNativeFn" in js


def test_gate_b_console_getter_trap_and_cdc_cleanup() -> None:
    js = CDPWeakMapShield.build_init_script()
    assert "getOwnPropertyDescriptor" in js
    assert '"stack"' in js
    assert '"id"' in js
    assert "cdc_" in js


def test_gate_c_all_seven_console_methods_wrapped() -> None:
    js = CDPWeakMapShield.build_init_script()
    for m in ("log", "debug", "info", "warn", "error", "table", "dir"):
        assert f'"{m}"' in js


def test_gate_d_latency_budget() -> None:
    t0 = time.perf_counter()
    CDPWeakMapShield.build_init_script()
    assert (time.perf_counter() - t0) * 1000.0 < 2.0


def test_gate_e_ast_anti_gaming_gate() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

