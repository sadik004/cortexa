"""Locked 5-Gate Verification Suite for TAB 50: Zero-DOM SSR Hydration & JSON-LD Harvester."""
from pathlib import Path
import time
import tracemalloc


from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.distill.hydration_harvester import ZeroDOMHydrationHarvester




SAMPLE_HTML = """
<html>
<head>
  <meta property="og:title" content="Cortexa Pro" />
  <script type="application/ld+json">{"@type": "Product", "name": "Cortexa", "price": "199.00"}</script>
</head>
<body>
  <script id="__NEXT_DATA__" type="application/json">{"props": {"pageProps": {"id": 42}}}</script>
  <script>self.__next_f.push([1, "1:{\\"rsc_item\\":\\"val\\"}\\n"])</script>
  <script>window.__INITIAL_STATE__ = {"user": "guest"};</script>
  <script>fetch("/api/v2/catalog/items");</script>
</body>
</html>
"""




def test_gate_a_functional_happy_path() -> None:
    harvester = ZeroDOMHydrationHarvester()
    res = harvester.harvest(SAMPLE_HTML)
    assert res["has_structured_payload"] is True
    assert res["next_data"]["props"]["pageProps"]["id"] == 42
    assert res["next_rsc_chunks"] == [{"rsc_item": "val"}]
    assert res["window_state"] == {"user": "guest"}
    assert res["json_ld"][0]["name"] == "Cortexa"
    assert res["open_graph"]["og:title"] == "Cortexa Pro"
    assert "/api/v2/catalog/items" in res["discovered_api_endpoints"]




def test_gate_b_edge_case_and_adversarial() -> None:
    harvester = ZeroDOMHydrationHarvester()
    empty = harvester.harvest("")
    assert empty["has_structured_payload"] is False
    malformed = harvester.harvest('<script id="__NEXT_DATA__">{bad_json</script>')
    assert malformed["next_data"] is None




def test_gate_c_sota_mathematical_invariant() -> None:
    harvester = ZeroDOMHydrationHarvester()
    multi_ld = '<script type="application/ld+json">[{"@type":"A"},{"@type":"B"}]</script>'
    res = harvester.harvest(multi_ld)
    assert len(res["json_ld"]) == 2
    assert res["has_structured_payload"] is True




def test_gate_d_latency_and_memory_leak_guard() -> None:
    harvester = ZeroDOMHydrationHarvester()
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(300):
        harvester.harvest(SAMPLE_HTML)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576




def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
