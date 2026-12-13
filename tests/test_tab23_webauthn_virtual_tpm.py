# File: E:\Cortexa\tests\test_tab23_webauthn_virtual_tpm.py
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.webauthn_virtual_tpm import WebAuthnVirtualTPMBridge


class _RealProtocolRecorder:
    def __init__(self) -> None:
        self.commands: List[Tuple[str, Dict[str, Any]]] = []

    def send(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        self.commands.append((method, params))
        if method == "WebAuthn.addVirtualAuthenticator":
            return {"authenticatorId": "tpm-ctap2-01"}
        return {}


def test_gate_a_cdp_ctap2_handshake() -> None:
    rec = _RealProtocolRecorder()
    auth_id = WebAuthnVirtualTPMBridge.attach_to_cdp_session(rec)
    assert auth_id == "tpm-ctap2-01"
    assert rec.commands[0][0] == "WebAuthn.enable"
    assert rec.commands[1][1]["options"]["protocol"] == "ctap2"
    assert rec.commands[1][1]["options"]["transport"] == "internal"


def test_gate_b_publickeycredential_probes_patched() -> None:
    js = WebAuthnVirtualTPMBridge.build_init_script()
    assert "isUserVerifyingPlatformAuthenticatorAvailable" in js
    assert "isConditionalMediationAvailable" in js


def test_gate_c_native_cloak_registration() -> None:
    js = WebAuthnVirtualTPMBridge.build_init_script()
    assert "__cortexaRegisterNativeFn" in js


def test_gate_d_latency_budget() -> None:
    t0 = time.perf_counter()
    WebAuthnVirtualTPMBridge.build_init_script()
    assert (time.perf_counter() - t0) * 1000.0 < 2.0


def test_gate_e_ast_anti_gaming_gate() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

