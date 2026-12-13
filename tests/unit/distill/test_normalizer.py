"""Locked 5-Gate Verification Suite for TAB 53: Unicode NFKC & PriceDecimal Normalizer."""
from decimal import Decimal
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.distill.normalizer import PriceDecimal, clean_text, parse_price, resolve_url


def test_gate_a_functional_happy_path() -> None:
    p = parse_price("Total: $\u200b1,499.\u200c99\u00a0USD")
    assert p is not None
    assert p == Decimal("1499.99")
    assert p == 1499.99
    assert isinstance(p, PriceDecimal)


def test_gate_b_edge_case_and_adversarial() -> None:
    assert clean_text("") == ""
    assert parse_price("Contact us for pricing") is None
    assert parse_price("＄２，５００.５０") == Decimal("2500.50")
    assert resolve_url("https://shop.io/catalog/page1", "../item/42") == "https://shop.io/item/42"


def test_gate_c_sota_mathematical_invariant() -> None:
    poisoned = "H\u200be\u200cl\u200dl\ufeffo\u00a0\u00adWorld"
    cleaned = clean_text(poisoned)
    assert cleaned == "Hello World"
    p4 = parse_price("Crypto: $0.0045")
    assert p4 == Decimal("0.0045")


def test_gate_d_latency_and_memory_leak_guard() -> None:
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        parse_price("＄1,\u200b999.95")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 150.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

