# File: E:\Cortexa\tests\test_tab17_v8_stack_shield.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.v8_stack_shield import V8BytecodeAndStackShield


def test_gate_a_forbidden_markers_embedded() -> None:
    js = V8BytecodeAndStackShield.build_init_script()
    for marker in V8BytecodeAndStackShield.FORBIDDEN_FRAME_MARKERS:
        assert marker in js


def test_gate_b_callsite_and_stack_descriptor_hooks() -> None:
    js = V8BytecodeAndStackShield.build_init_script()
    assert "prepareStackTrace" in js
    assert "getFileName" in js
    assert "getFunctionName" in js
    assert "Error.prototype" in js


def test_gate_c_registers_native_cloak() -> None:
    js = V8BytecodeAndStackShield.build_init_script()
    assert "__cortexaRegisterNativeFn" in js


def test_gate_d_latency_budget() -> None:
    t0 = time.perf_counter()
    V8BytecodeAndStackShield.build_init_script()
    assert (time.perf_counter() - t0) * 1000.0 < 2.0


def test_gate_e_ast_anti_gaming_gate() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

