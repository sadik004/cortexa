# File: E:\Cortexa\tests\test_tab02_models.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.contracts.models import (
    ApiResponse,
    BoundingBox,
    DOMElement,
    DomainBypassRecipeDTO,
    ExtractionRecord,
    ResolutionResult,
    ResolutionStrategy,
    SitePlaybookDTO,
    TransportTier,
)


def test_gate_a_bounding_box_and_dom_element_geometry() -> None:
    box = BoundingBox(x=100.0, y=200.0, width=80.0, height=40.0)
    assert box.center == (140.0, 220.0)
    assert box.area == 3200.0
    assert box.as_tuple == (100.0, 200.0, 180.0, 240.0)
    el = DOMElement(tag="button", text="Buy", selector="#buy", bbox=box, index=1)
    assert el.model_dump()["bbox"]["width"] == 80.0


def test_gate_b_negative_geometry_and_bidirectional_url_sync() -> None:
    neg_box = BoundingBox(x=10.0, y=10.0, width=-5.0, height=20.0)
    assert neg_box.area == 0.0

    r1 = ExtractionRecord(text="Item", href="https://example.com/p1")
    assert r1.url == "https://example.com/p1"
    r2 = ExtractionRecord(text="Item2", url="https://example.com/p2", attributes={"price": "49.99"})
    assert r2.href == "https://example.com/p2"
    assert r2.get("price") == "49.99"
    assert r2.get("missing", "fallback") == "fallback"


def test_gate_c_api_response_bytes_str_dict_and_status_codes() -> None:
    resp_ok = ApiResponse(status_code=200, data=b'{"ok": true}', etag='"e1"', tier_used=TransportTier.T2_JA4_TLS)
    assert resp_ok.ok is True
    assert resp_ok.json() == {"ok": True}
    assert resp_ok.text == '{"ok": true}'
    assert resp_ok.to_dict()["tier_used"] == "T2_JA4_TLS"

    resp_err = ApiResponse(status_code=403, data={"error": "blocked"})
    assert resp_err.ok is False
    assert resp_err.json()["error"] == "blocked"


def test_gate_d_playbook_bypass_dto_and_latency_budget() -> None:
    t0 = time.perf_counter()
    recipe = DomainBypassRecipeDTO(domain="daraz.com.bd", winning_tier=TransportTier.T2_JA4_TLS)
    pb = SitePlaybookDTO(
        playbook_id="pb_01",
        domain="daraz.com.bd",
        url_pattern=r"^https://www\.daraz\.com\.bd/products/.*",
        field_selectors={"title": "h1.pdp-mod-product-badge-title"},
    )
    res = ResolutionResult(selector="#old", resolved_selector="#new", strategy=ResolutionStrategy.GIOU_VISUAL, confidence=0.94)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert recipe.to_dict()["winning_tier"] == "T2_JA4_TLS"
    assert pb.model_dump()["domain"] == "daraz.com.bd"
    assert res.to_dict()["strategy"] == "giou_visual"
    assert elapsed_ms < 5.0


def test_gate_e_ast_and_l0_purity_audit() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report.passed is True, f"Architecture gate failed: {report.violations}"

