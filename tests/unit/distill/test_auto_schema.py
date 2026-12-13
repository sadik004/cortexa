"""Locked 5-Gate Verification Suite for TAB 54: AutoSchema Wrapper Induction & Self-Healing."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.distill.auto_schema import AutoSchemaSynthesizer

SAMPLE_P1 = """
<div>
  <h1 data-testid="item-title">RTX 5090 Founders Edition</h1>
  <span>Retail Price:</span>
  <span class="price-v1">$1999.00</span>
  <script type="application/ld+json">{"sku": "NV-5090"}</script>
</div>
"""

DRIFTED_P2 = """
<div>
  <h1 data-testid="item-title">RTX 5080 Super</h1>
  <span>Retail Price:</span>
  <strong class="completely-new-class">$1199.00</strong>
  <script type="application/ld+json">{"sku": "NV-5080"}</script>
</div>
"""


def test_gate_a_functional_happy_path() -> None:
    synth = AutoSchemaSynthesizer()
    schema = synth.learn_from_sample(
        "gpu_store",
        SAMPLE_P1,
        {"title": "RTX 5090 Founders Edition", "price": "$1999.00", "sku": "NV-5090"},
    )
    extracted = synth.extract_with_schema(SAMPLE_P1, schema)
    assert extracted == {"title": "RTX 5090 Founders Edition", "price": "$1999.00", "sku": "NV-5090"}


def test_gate_b_edge_case_and_adversarial() -> None:
    synth = AutoSchemaSynthesizer()
    schema = synth.learn_from_sample(
        "gpu_store",
        SAMPLE_P1,
        {"title": "RTX 5090 Founders Edition", "price": "$1999.00", "sku": "NV-5090"},
    )
    healed = synth.extract_with_schema(DRIFTED_P2, schema)
    assert healed["title"] == "RTX 5080 Super"
    assert healed["price"] == "$1199.00"
    assert healed["sku"] == "NV-5080"


def test_gate_c_sota_mathematical_invariant() -> None:
    synth = AutoSchemaSynthesizer()
    schema = synth.learn_from_sample("gpu_store", SAMPLE_P1, {"title": "RTX 5090 Founders Edition"})
    assert schema.rules["title"].attrs == {"data-testid": "item-title"}
    assert "item-title" in schema.to_json()


def test_gate_d_latency_and_memory_leak_guard() -> None:
    synth = AutoSchemaSynthesizer()
    schema = synth.learn_from_sample("gpu_store", SAMPLE_P1, {"title": "RTX 5090 Founders Edition", "price": "$1999.00"})
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(300):
        synth.extract_with_schema(DRIFTED_P2, schema)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

