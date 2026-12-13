from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.extraction.graphql_reverse_parser import GraphQLClairvoyanceReverseParser





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/extraction/graphql_reverse_parser.py").read_text(encoding="utf-8"),

        virtual_rel_path="extraction/graphql_reverse_parser.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/extraction/graphql_reverse_parser.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['BatchQueryRequest', 'GraphQLClairvoyanceReverseParser', 'GraphQLProtectedAttributeAuditor', 'GraphQLSecurityAuditor', 'MasterGraphQLDeepLogicEngine']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/extraction/graphql_reverse_parser.py: {missing_syms}"





def test_gate_b_suggestion_regex_extraction() -> None:

    parser = GraphQLClairvoyanceReverseParser()

    err = 'Did you mean "price", "productTitle"?'

    suggs = parser.extract_field_suggestions(err)

    assert "price" in suggs

    assert "productTitle" in suggs





def test_gate_c_zero_mock_batch_building() -> None:

    parser = GraphQLClairvoyanceReverseParser()

    req = parser.build_aliased_batch("product", ["101", "102"], ["id", "title"])

    assert "item_0: product" in req.batch_query_string

    assert "item_1: product" in req.batch_query_string

    assert len(req.aliases) == 2





def test_gate_d_boundary_empty_ids() -> None:

    parser = GraphQLClairvoyanceReverseParser()

    req = parser.build_aliased_batch("product", [], ["id"])

    assert len(req.aliases) == 0





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    parser = GraphQLClairvoyanceReverseParser()

    t0 = time.perf_counter()

    for _ in range(500):

        parser.build_aliased_batch("item", ["1", "2", "3"], ["name"])

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 10.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
