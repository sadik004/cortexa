"""Locked 5-Gate Verification Suite for TAB 114: W3C Service Worker & CacheStorage Harvester."""

from __future__ import annotations





from pathlib import Path

import time

import tracemalloc





from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.extraction.service_worker_harvester import (

    CachedAPIEntry,

    ServiceWorkerCacheHarvester,

)









def test_service_worker_cache_storage_harvester_extracts_json() -> None:

    """Verbatim Section 7 canonical test function."""

    harvester = ServiceWorkerCacheHarvester()

    js = harvester.build_cache_storage_dump_js()

    assert "caches.keys()" in js





    raw_dump = [

        {

            "cache_name": "pwa-api-v1",

            "request_url": "https://example.com/api/v1/catalog",

            "status": 200,

            "body_text": '{"items":[{"id":1,"name":"Widget"}]}',

        },

        {

            "cache_name": "pwa-assets",

            "request_url": "https://example.com/app.css",

            "status": 200,

            "body_text": "body { color: black; }",

        },

    ]

    entries = harvester.parse_cached_entries(raw_dump, url_filter="/api/")

    assert len(entries) == 1

    assert entries[0].json_payload["items"][0]["name"] == "Widget"









def test_gate_a_canonical_section_7_verification() -> None:

    harvester = ServiceWorkerCacheHarvester()

    assert "caches.keys()" in harvester.build_cache_storage_dump_js()

    entries = harvester.parse_cached_entries(

        [{"cache_name": "pwa-api-v1", "request_url": "https://example.com/api/v1/catalog", "status": 200, "body_text": '{"items":[{"id":1,"name":"Widget"}]}'}],

        url_filter="/api/",

    )

    assert len(entries) == 1

    assert entries[0].json_payload["items"][0]["name"] == "Widget"









def test_gate_b_non_json_and_url_filter_exclusion() -> None:

    harvester = ServiceWorkerCacheHarvester()

    raw = [

        {"cache_name": "c1", "request_url": "https://x.io/graphql", "status": 200, "body_text": '{"data":{"ok":true}}'},

        {"cache_name": "c1", "request_url": "https://x.io/graphql", "status": 200, "body_text": "{invalid_json"},

    ]

    res = harvester.parse_cached_entries(raw, url_filter="graphql")

    assert len(res) == 1

    assert isinstance(res[0], CachedAPIEntry)

    assert harvester.parse_cached_entries(raw, url_filter="/nonexistent/") == []









def test_gate_c_status_and_cache_metadata_preservation() -> None:

    harvester = ServiceWorkerCacheHarvester()

    raw = [{"cache_name": "v2-store", "request_url": "https://x.io/api/items", "status": 201, "body_text": "[1, 2, 3]"}]

    res = harvester.parse_cached_entries(raw)

    assert len(res) == 1

    assert res[0].cache_name == "v2-store"

    assert res[0].status == 201

    assert res[0].json_payload == [1, 2, 3]









def test_gate_d_latency_and_memory_leak_guard() -> None:

    harvester = ServiceWorkerCacheHarvester()

    raw = [{"cache_name": "c", "request_url": "https://x.io/api/v1", "status": 200, "body_text": '{"k":"v"}'}] * 10

    tracemalloc.start()

    t0 = time.perf_counter()

    for _ in range(300):

        _ = harvester.parse_cached_entries(raw, url_filter="/api/")

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    _, peak_bytes = tracemalloc.get_traced_memory()

    tracemalloc.stop()

    assert elapsed_ms < 200.0

    assert peak_bytes < 524_288









def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_directory(check_stubs=True)

    assert report["passed"] is True, f"AST/DAG violation: {report}"
