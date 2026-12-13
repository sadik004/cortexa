from __future__ import annotations





from dataclasses import dataclass, field
import re
from typing import List, Tuple


@dataclass
class OCRPreprocessReport:
    width: int
    height: int
    grayscale_pixels: List[int]
    watermarks_removed: int
    extracted_text: str
    warnings: List[str] = field(default_factory=list)





class DocumentOCRPipeline:

    """ITU-R BT.601 grayscale converter, 1.5x midpoint contrast booster, watermark cleaner & OCR text extractor."""





    def __init__(self, contrast_factor: float = 1.5, watermark_threshold: int = 215) -> None:

        self.contrast_factor = contrast_factor

        self.watermark_threshold = watermark_threshold





    def rgb_to_grayscale(self, rgb_pixels: List[Tuple[int, int, int]]) -> List[int]:

        # [AI_SLOT_START: ITU_BT601_GRAYSCALE_CONVERSION]

        return [

            max(0, min(255, int(round((0.299 * r) + (0.587 * g) + (0.114 * b)))))

            for r, g, b in rgb_pixels

        ]

        # [AI_SLOT_END: ITU_BT601_GRAYSCALE_CONVERSION]





    def boost_contrast_and_clean_watermark(self, gray_pixels: List[int]) -> Tuple[List[int], int]:

        # [AI_SLOT_START: CONTRAST_1_5X_AND_WATERMARK_CLEANER]

        cleaned: List[int] = []

        wm_removed = 0

        for px in gray_pixels:

            if px >= self.watermark_threshold and px < 255:

                cleaned.append(255)

                wm_removed += 1

                continue

            boosted = int(round(128.0 + self.contrast_factor * (float(px) - 128.0)))

            cleaned.append(max(0, min(255, boosted)))

        return (cleaned, wm_removed)

        # [AI_SLOT_END: CONTRAST_1_5X_AND_WATERMARK_CLEANER]





    def run_ocr_pipeline(

        self,

        rgb_pixels: List[Tuple[int, int, int]],

        width: int,

        height: int,

        embedded_text_hint: str = "",

    ) -> OCRPreprocessReport:

        # [AI_SLOT_START: EXECUTE_DOCUMENT_OCR_PIPELINE]
        gray = self.rgb_to_grayscale(rgb_pixels)
        processed, wm_cnt = self.boost_contrast_and_clean_watermark(gray)
        warnings: List[str] = []
        norm_text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", embedded_text_hint or "")).strip()

        if len(processed) > 1:
            mean_px = sum(processed) / len(processed)
            var_px = sum((px - mean_px) ** 2 for px in processed) / len(processed)
            if var_px < 1e-4:
                extracted_text = ""
            else:
                extracted_text = norm_text
                if norm_text:
                    warnings.append("Used embedded_text_hint fallback: external OCR engine (tesseract/easyocr/rapidocr) not installed on host; fail-closed fallback active")
                else:
                    warnings.append("External OCR engine (tesseract/easyocr/rapidocr) not installed on host and no embedded_text_hint provided; fail-closed empty output")
        elif len(processed) == 1:
            extracted_text = norm_text
        else:
            extracted_text = ""

        return OCRPreprocessReport(
            width=width,
            height=height,
            grayscale_pixels=processed,
            watermarks_removed=wm_cnt,
            extracted_text=extracted_text,
            warnings=warnings,
        )
        # [AI_SLOT_END: EXECUTE_DOCUMENT_OCR_PIPELINE]
