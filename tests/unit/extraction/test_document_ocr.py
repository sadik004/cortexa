from __future__ import annotations





import ast

import hashlib





import time

from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate

from cortexa.extraction.document_ocr import DocumentOCRPipeline, OCRPreprocessReport





def test_gate_a_architecture_and_layer_purity() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    report = gate.audit_source_text(

        Path("src/cortexa/extraction/document_ocr.py").read_text(encoding="utf-8"),

        virtual_rel_path="extraction/document_ocr.py",

        check_mock=True,

        check_stubs=True,

    )

    assert len(report) == 0, f"Architecture violations detected: {report}"

    src_raw = Path("src/cortexa/extraction/document_ocr.py").read_text(encoding="utf-8")

    assert "[AI_SLOT_START:" in src_raw and "[AI_SLOT_END:" in src_raw, "Mandatory @AI_SLOT markers stripped!"

    assert "# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT" not in src_raw and "# --- Origin:" not in src_raw, "Legacy bloat marker detected!"

    defined_names = {n.name for n in ast.parse(src_raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}

    missing_syms = set(['DocumentOCRPipeline', 'OCRPreprocessReport']) - defined_names

    assert not missing_syms, f"Canonical symbols missing from src/cortexa/extraction/document_ocr.py: {missing_syms}"





def test_gate_b_grayscale_and_1_5x_contrast_math() -> None:

    ocr = DocumentOCRPipeline(contrast_factor=1.5, watermark_threshold=220)

    rep = ocr.run_ocr_pipeline([(40, 40, 40), (230, 230, 230)], width=2, height=1, embedded_text_hint="Invoice #402")

    assert isinstance(rep, OCRPreprocessReport)

    assert rep.grayscale_pixels[0] == 0

    assert rep.grayscale_pixels[1] == 255

    assert rep.watermarks_removed == 1

    assert rep.extracted_text == "Invoice #402"





def test_gate_c_zero_mock_html_tag_stripping() -> None:

    ocr = DocumentOCRPipeline()

    rep = ocr.run_ocr_pipeline([(255, 255, 255)], 1, 1, "<p>Total: <b>$199.00</b></p>")

    assert rep.extracted_text == "Total: $199.00"





def test_gate_d_boundary_empty_image() -> None:

    ocr = DocumentOCRPipeline()

    rep = ocr.run_ocr_pipeline([], 0, 0)

    assert rep.grayscale_pixels == []

    assert rep.watermarks_removed == 0





def test_gate_e_ast_anti_gaming_and_latency() -> None:

    ocr = DocumentOCRPipeline()

    pixels = [(100, 120, 140), (225, 225, 225)] * 500

    t0 = time.perf_counter()

    rep = ocr.run_ocr_pipeline(pixels, 100, 10, "Fast OCR")

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert len(rep.grayscale_pixels) == 1000

    assert elapsed_ms < 10.0





def test_gate_f_full_codebase_dag_and_zero_stub_gate() -> None:

    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))

    rep = gate.audit_directory(check_mock_in_tests=True, check_stubs=True)

    assert rep["passed"] is True, f"Full codebase AST/DAG violation: {rep}"
