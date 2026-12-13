"""Locked 5-Gate Verification Suite for TAB 80: Quant EDGAR PiT & NASDAQ ITCH 5.0 Parser."""
from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.gateways.quant_itch import QuantPiTAndITCHEngine


def test_gate_a_functional_happy_path() -> None:
    eng = QuantPiTAndITCHEngine(whale_dollar_threshold=50_000.0)
    raw = eng.encode_itch50_add_order("NVDA", order_ref=9001, shares=500, price_usd=140.25, side="B")
    parsed = eng.parse_itch50_stream(raw)
    assert len(parsed) == 1
    ev = parsed[0]
    assert ev.symbol == "NVDA"
    assert ev.price == 140.25
    assert ev.notional_usd == 70125.0
    assert ev.is_whale_order is True


def test_gate_b_edge_case_and_adversarial() -> None:
    eng = QuantPiTAndITCHEngine()
    assert eng.parse_itch50_stream(b"") == []
    with pytest.raises(ValueError):
        eng.align_pit_filing("AAPL", "320193", period_end_epoch=2000, sec_dissemination_epoch=1000, metrics={})


def test_gate_c_sota_mathematical_invariant() -> None:
    eng = QuantPiTAndITCHEngine()
    aligned = eng.align_pit_filing("AAPL", "320193", period_end_epoch=1700000000, sec_dissemination_epoch=1700086400, metrics={"eps": 6.42})
    assert aligned["knowledge_timestamp"] > aligned["event_timestamp"]
    assert aligned["publication_lag_seconds"] == 86400
    assert aligned["lookahead_safe"] is True


def test_gate_d_latency_and_memory_leak_guard() -> None:
    eng = QuantPiTAndITCHEngine()
    frame = eng.encode_itch50_add_order("MSFT", 1, 100, 420.50) * 10
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(250):
        eng.parse_itch50_stream(frame)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

