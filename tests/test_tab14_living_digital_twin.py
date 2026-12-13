# File: E:\Cortexa\tests\test_tab14_living_digital_twin.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.living_digital_twin import LivingDigitalTwinManager


def test_gate_a_aged_twin_creation_and_coherence(tmp_path: Path) -> None:
    mgr = LivingDigitalTwinManager(db_path=tmp_path / "twins.db")
    twin = mgr.get_or_create_twin("persona-dhaka-01", age_days=20)
    assert (time.time() - twin.created_at_epoch) >= 19.9 * 86400.0
    assert 52.0 <= twin.typing_wpm_mean <= 86.0
    assert 0.18 <= twin.cursor_sigma <= 0.32
    assert twin.hardware_profile.validate_coherence() is True


def test_gate_b_cross_process_persistence(tmp_path: Path) -> None:
    db = tmp_path / "persist.db"
    m1 = LivingDigitalTwinManager(db_path=db)
    t1 = m1.get_or_create_twin("persona-persist-07")
    t1.visit_count += 4
    t1.local_storage["https://shop.com"] = {"cart_id": "c99"}
    m1.save_twin(t1)

    m2 = LivingDigitalTwinManager(db_path=db)
    t2 = m2.get_or_create_twin("persona-persist-07")
    assert t2.canvas_seed == t1.canvas_seed
    assert t2.visit_count == 5
    assert t2.local_storage["https://shop.com"]["cart_id"] == "c99"


def test_gate_c_distinct_personas_get_distinct_seeds(tmp_path: Path) -> None:
    mgr = LivingDigitalTwinManager(db_path=tmp_path / "multi.db")
    t_a = mgr.get_or_create_twin("user-alpha")
    t_b = mgr.get_or_create_twin("user-beta")
    assert t_a.canvas_seed != t_b.canvas_seed


def test_gate_d_latency_budget(tmp_path: Path) -> None:
    mgr = LivingDigitalTwinManager(db_path=tmp_path / "fast.db")
    t0 = time.perf_counter()
    mgr.get_or_create_twin("fast-persona")
    assert (time.perf_counter() - t0) * 1000.0 < 25.0


def test_gate_e_ast_anti_gaming_gate() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

