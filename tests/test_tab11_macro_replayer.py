# File: E:\Cortexa\tests\test_tab11_macro_replayer.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.knowledge.macro_replayer import ActionMacroStore, MacroStep


def test_gate_a_save_and_instantiate_parameterized_awm_macro(tmp_path: Path) -> None:
    store = ActionMacroStore(db_path=tmp_path / "macro.db")
    store.save_macro(
        domain="github.com",
        macro_name="login_flow",
        steps=[
            MacroStep(action="click", selector="#cookie-accept"),
            MacroStep(action="type", selector="#login_field", value_template="{username}"),
            MacroStep(action="type", selector="#password", value_template="{password}"),
            MacroStep(action="click", selector="input[type='submit']"),
        ],
    )
    plan = store.instantiate_plan("github.com", "login_flow", {"username": "sadik", "password": "secret"})
    assert plan is not None and len(plan) == 4
    assert plan[1]["value"] == "sadik"
    assert plan[2]["value"] == "secret"


def test_gate_b_missing_macro_returns_none(tmp_path: Path) -> None:
    store = ActionMacroStore(db_path=tmp_path / "missing.db")
    assert store.instantiate_plan("unknown.com", "no_macro") is None


def test_gate_c_macro_overwrite_idempotency(tmp_path: Path) -> None:
    store = ActionMacroStore(db_path=tmp_path / "overwrite.db")
    store.save_macro("site.com", "search", [MacroStep(action="type", selector="#q1", value_template="{q}")])
    store.save_macro("site.com", "search", [MacroStep(action="type", selector="#q2", value_template="{q}")])
    plan = store.instantiate_plan("site.com", "search", {"q": "gpu"})
    assert plan is not None and len(plan) == 1 and plan[0]["selector"] == "#q2"


def test_gate_d_instantiation_latency_budget(tmp_path: Path) -> None:
    store = ActionMacroStore(db_path=tmp_path / "lat.db")
    store.save_macro("fast.com", "m1", [MacroStep(action="click", selector="#btn")])
    t0 = time.perf_counter()
    assert store.instantiate_plan("fast.com", "m1") is not None
    assert (time.perf_counter() - t0) * 1000.0 < 15.0


def test_gate_e_ast_audit() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

