"""Locked 5-Gate Verification Suite for TAB 38: Layer-4 Socket TTL/MTU/MSS Aligner."""
from pathlib import Path
import time
import tracemalloc


from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.transport.socket_l4_aligner import SocketL4PersonaAligner




def test_gate_a_functional_happy_path() -> None:
    aligner = SocketL4PersonaAligner("windows11")
    res = aligner.align_socket_parameters()
    assert res["status"] == "configured"
    assert res["recommended_ttl"] == 128
    assert res["socket_mtu"] - res["socket_mss"] == 40




def test_gate_b_edge_case_and_adversarial() -> None:
    mac_aligner = SocketL4PersonaAligner("macOS_Sonoma")
    res_mac = mac_aligner.align_socket_parameters()
    assert res_mac["target_os"] == "macos"
    assert res_mac["recommended_ttl"] == 64
    assert res_mac["window_size"] == 65535




def test_gate_c_sota_mathematical_invariant() -> None:
    for os_name, expected_ttl in [("windows11", 128), ("linux", 64), ("macos", 64)]:
        rep = SocketL4PersonaAligner(os_name).align_socket_parameters()
        assert rep["recommended_ttl"] == expected_ttl
        assert rep["socket_mss"] == 1460




def test_gate_d_latency_and_memory_leak_guard() -> None:
    aligner = SocketL4PersonaAligner("linux")
    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(200):
        aligner.align_socket_parameters()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576




def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
