# File: E:\Cortexa\tests\test_tab03_config.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.contracts.config import AuthConfig, AutomationConfig, CortexaConfig


def test_gate_a_auth_config_env_resolution_and_headers() -> None:
    fake_env = {
        "CORTEXA_API_KEY": "cx_live_001",
        "CORTEXA_BEARER_TOKEN": "jwt_xyz_987",
    }
    base_headers = {"X-Custom": "1"}
    auth = AuthConfig(headers=base_headers).resolve(env=fake_env)
    assert auth.api_key == "cx_live_001"
    assert auth.bearer_token == "jwt_xyz_987"
    hdrs = auth.to_auth_headers()
    assert hdrs["X-API-Key"] == "cx_live_001"
    assert hdrs["Authorization"] == "Bearer jwt_xyz_987"
    assert hdrs["X-Custom"] == "1"
    assert "X-API-Key" not in base_headers


def test_gate_b_precedence_order_and_legacy_fallback() -> None:
    env_both = {"CORTEXA_API_KEY": "primary_cx", "BP_API_KEY": "legacy_bp"}
    assert AuthConfig().resolve(env=env_both).api_key == "primary_cx"
    assert AuthConfig().resolve(env={"BP_API_KEY": "legacy_bp"}).api_key == "legacy_bp"
    assert AuthConfig(api_key="explicit_override").resolve(env=env_both).api_key == "explicit_override"


def test_gate_c_cortexa_config_serialization_and_alias() -> None:
    cfg = CortexaConfig()
    assert cfg.browser.profile_id == "win11_nvidia_rtx4070"
    assert AutomationConfig is CortexaConfig
    d = cfg.to_dict()
    assert d["browser"]["viewport_width"] == 1920
    assert d["retry"]["max_attempts"] == 3


def test_gate_d_latency_budget() -> None:
    t0 = time.perf_counter()
    for _ in range(100):
        AuthConfig().resolve(env={"CORTEXA_API_KEY": "k"}).to_auth_headers()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 10.0


def test_gate_e_l0_purity_check() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report.passed is True

