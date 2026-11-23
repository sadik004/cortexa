from __future__ import annotations





import collections

import math

import re

from dataclasses import dataclass

from typing import Literal

from pydantic import BaseModel, Field





@dataclass

class EntropyAuditReport:

    entropy_bits: float

    char_count: int

    classification: Literal["HEALTHY", "BLANK_TRAP", "ENCRYPTED_NOISE"]

    is_valid: bool





class ShannonEntropyGuard:

    """O(N) Shannon information entropy analyzer for detecting blank bot traps and encrypted noise."""





    def __init__(self, min_entropy: float = 2.0, max_entropy: float = 6.5) -> None:

        self.min_entropy = min_entropy

        self.max_entropy = max_entropy





    def calculate_entropy(self, text: str) -> float:

        # [AI_SLOT_START: CALCULATE_SHANNON_ENTROPY]

        if not text:

            return 0.0

        n = len(text)

        counts = collections.Counter(text)

        entropy = 0.0

        for count in counts.values():

            p = count / float(n)

            if p > 0.0:

                entropy -= p * math.log2(p)

        return entropy

        # [AI_SLOT_END: CALCULATE_SHANNON_ENTROPY]





    def audit_content(self, text: str) -> EntropyAuditReport:

        # [AI_SLOT_START: AUDIT_CONTENT_ENTROPY]

        stripped = text.strip()

        n = len(text)

        if len(stripped) < 10:

            entropy = self.calculate_entropy(text)

            return EntropyAuditReport(

                entropy_bits=entropy,

                char_count=n,

                classification="BLANK_TRAP",

                is_valid=False,

            )

        entropy = self.calculate_entropy(text)

        if entropy < self.min_entropy:

            return EntropyAuditReport(

                entropy_bits=entropy,

                char_count=n,

                classification="BLANK_TRAP",

                is_valid=False,

            )

        sample = stripped[:4096]

        ws_count = sample.count(" ") + sample.count("\n") + sample.count("\t")

        if len(sample) >= 24 and ws_count <= len(sample) // 48 and sample.isascii():

            if re.fullmatch(r"[A-Za-z0-9+/=_-]{24,}|[0-9a-fA-F]{24,}", sample):

                return EntropyAuditReport(

                    entropy_bits=entropy,

                    char_count=n,

                    classification="ENCRYPTED_NOISE",

                    is_valid=False,

                )

        # HTML script-to-text ratio & visible text entropy analysis
        low_text = text.lower()
        is_html = "<html" in low_text or "<body" in low_text or "<script" in low_text or "<div" in low_text
        if is_html:
            scripts = "".join(re.findall(r"<script[\s\S]*?</script>", text, re.IGNORECASE))
            styles = "".join(re.findall(r"<style[\s\S]*?</style>", text, re.IGNORECASE))
            cleaned_html = re.sub(r"<script[\s\S]*?</script>", "", text, flags=re.IGNORECASE)
            cleaned_html = re.sub(r"<style[\s\S]*?</style>", "", cleaned_html, flags=re.IGNORECASE)
            visible_text = re.sub(r"<[^>]+>", " ", cleaned_html)
            visible_text = re.sub(r"\s+", " ", visible_text).strip()

            script_bytes = len(scripts) + len(styles)
            visible_bytes = len(visible_text)
            script_ratio = script_bytes / max(1, len(text))

            # Challenge / bot-shield pages typically have tiny visible text and massive obfuscated script payload
            if (script_ratio > 0.45 and visible_bytes < 1500) or (script_bytes > 2000 and visible_bytes < 500):
                return EntropyAuditReport(
                    entropy_bits=entropy,
                    char_count=n,
                    classification="ENCRYPTED_NOISE",
                    is_valid=False,
                )

            if visible_text and len(visible_text) >= 10:
                vis_entropy = self.calculate_entropy(visible_text)
                if vis_entropy > self.max_entropy:
                    return EntropyAuditReport(
                        entropy_bits=vis_entropy,
                        char_count=n,
                        classification="ENCRYPTED_NOISE",
                        is_valid=False,
                    )

        if not stripped.isascii():
            ctrl_hits = sum(1 for ch in sample if ord(ch) < 32 and ch not in "\r\n\t")
            if ctrl_hits / max(1, len(sample)) > 0.05:
                return EntropyAuditReport(
                    entropy_bits=entropy,
                    char_count=n,
                    classification="ENCRYPTED_NOISE",
                    is_valid=False,
                )

        if entropy > self.max_entropy:
            return EntropyAuditReport(
                entropy_bits=entropy,
                char_count=n,
                classification="ENCRYPTED_NOISE",
                is_valid=False,
            )

        return EntropyAuditReport(

            entropy_bits=entropy,

            char_count=n,

            classification="HEALTHY",

            is_valid=True,

        )

        # [AI_SLOT_END: AUDIT_CONTENT_ENTROPY]

class QualitySentinel:

    """Screens DOM elements for zero-rect/transparent honeypot traps and tracks sliding-window extraction drift."""





    def __init__(self, max_failure_ratio: float = 0.5, window_size: int = 5) -> None:

        self.max_failure_ratio = max_failure_ratio

        self.window_size = max(1, window_size)

        self.history: list[bool] = []





    def is_honeypot_element(self, style_display: str = "block", opacity: float = 1.0, width: float = 100.0, height: float = 30.0) -> bool:

        if style_display.strip().lower() == "none" or opacity <= 0.01:

            return True

        if width <= 1.0 or height <= 1.0:

            return True

        return False





    def record_extraction_validity(self, is_valid: bool) -> bool:

        self.history.append(is_valid)

        if len(self.history) > self.window_size:

            self.history = self.history[-self.window_size :]

        failures = sum(1 for ok in self.history if not ok)

        return (failures / float(len(self.history))) > self.max_failure_ratio
