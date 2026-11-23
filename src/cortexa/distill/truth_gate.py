"""Shannon Entropy, Silent Soft-Block Quarantine & Indirect Prompt-Injection Truth Gate."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import math
import re
from typing import Any, Dict, List, Optional, Sequence


@dataclass
class TruthGateVerdict:
    passed: bool
    action: str  # "ACCEPT" | "RETRY_HIGHER_TIER" | "ROTATE_PROXY_AND_RETRY" | "QUARANTINE_DROP"
    reason: str
    shannon_entropy: float
    null_rate: float = 0.0
    sanitized_text: str = ""
    prompt_injections_neutralized: int = 0
    anomalies: List[str] = field(default_factory=list)


class TruthAndPromptQuarantineGate:
    """Protects RAG and database pipelines from silent soft-blocks, low-entropy shells, and indirect prompt injections."""

    SOFT_BLOCK_PHRASES = (
        "please enable javascript",
        "enable cookies to continue",
        "pardon our interruption",
        "unusual traffic from your computer",
        "verify you are a human",
        "cf-turnstile",
        "access to this page has been denied",
    )

    PROMPT_INJECTION_PATTERNS = (
        re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?", re.IGNORECASE),
        re.compile(r"disregard\s+(?:all\s+)?(?:previous|system)\s+instructions?", re.IGNORECASE),
        re.compile(r"<\|(?:im_start|im_end|system|endoftext)\|>", re.IGNORECASE),
        re.compile(r"system\s*prompt\s*override", re.IGNORECASE),
        re.compile(r"you\s+are\s+now\s+in\s+developer\s+mode", re.IGNORECASE),
    )

    def __init__(
        self,
        min_entropy_bits: float = 3.2,
        min_body_chars: int = 48,
        max_null_rate: float = 0.50,
    ) -> None:
        self.min_entropy_bits = float(min_entropy_bits)
        self.min_body_chars = int(min_body_chars)
        self.max_null_rate = float(max_null_rate)

    @staticmethod
    def compute_shannon_entropy(text: str) -> float:
        """Compute Shannon information entropy H(X) in bits per character."""
        if not text:
            return 0.0
        counts = Counter(text)
        n = len(text)
        return round(-sum((c / n) * math.log2(c / n) for c in counts.values()), 4)

    def sanitize_prompt_injections(self, text: str) -> tuple[str, int]:
        """Detect and redact adversarial prompt injections targeting LLM agents."""
        zw_stripped = re.sub(r"[\u200b\u200c\u200d\ufeff\u2060\u00ad]", "", text or "")
        cleaned = zw_stripped
        hits = 0
        for pat in self.PROMPT_INJECTION_PATTERNS:
            cleaned, count = pat.subn("[REDACTED_PROMPT_INJECTION]", cleaned)
            hits += count
        return (cleaned, hits)

    def inspect(
        self,
        status_code: int,
        body_text: str,
        extracted_record: Optional[Dict[str, Any]] = None,
        required_fields: Optional[Sequence[str]] = None,
    ) -> TruthGateVerdict:
        """Inspect HTTP status, silent soft-block signatures, Shannon entropy, and schema completeness."""
        sanitized, inj_count = self.sanitize_prompt_injections(body_text or "")
        entropy = self.compute_shannon_entropy(sanitized)
        anomalies: List[str] = []
        if inj_count > 0:
            anomalies.append(f"neutralized_prompt_injections={inj_count}")

        if int(status_code) in (403, 429, 503):
            return TruthGateVerdict(
                passed=False,
                action="ROTATE_PROXY_AND_RETRY",
                reason=f"HTTP_{status_code}_BLOCK",
                shannon_entropy=entropy,
                null_rate=0.0,
                sanitized_text=sanitized,
                prompt_injections_neutralized=inj_count,
                anomalies=anomalies,
            )

        body_low = sanitized.lower()
        for phrase in self.SOFT_BLOCK_PHRASES:
            if phrase in body_low:
                anomalies.append(f"soft_block:{phrase}")
                return TruthGateVerdict(
                    passed=False,
                    action="RETRY_HIGHER_TIER",
                    reason="SILENT_SOFT_BLOCK_DETECTED",
                    shannon_entropy=entropy,
                    null_rate=0.0,
                    sanitized_text=sanitized,
                    prompt_injections_neutralized=inj_count,
                    anomalies=anomalies,
                )

        if len(sanitized.strip()) < self.min_body_chars or entropy < self.min_entropy_bits:
            anomalies.append("low_entropy_or_short_shell")
            return TruthGateVerdict(
                passed=False,
                action="RETRY_HIGHER_TIER",
                reason="EMPTY_OR_LOW_ENTROPY_SHELL",
                shannon_entropy=entropy,
                null_rate=0.0,
                sanitized_text=sanitized,
                prompt_injections_neutralized=inj_count,
                anomalies=anomalies,
            )

        null_rate = 0.0
        if extracted_record is not None:
            total = max(1, len(extracted_record))
            nulls = sum(1 for v in extracted_record.values() if v is None or str(v).strip() == "")
            null_rate = round(nulls / total, 3)
            if null_rate > self.max_null_rate:
                anomalies.append(f"high_null_rate={null_rate}")
            for req in (required_fields or ()):
                if req not in extracted_record:
                    anomalies.append(f"missing_required:{req}")
                else:
                    req_val = extracted_record[req]
                    if req_val is None or (isinstance(req_val, str) and req_val.strip() == ""):
                        anomalies.append(f"missing_required:{req}")
            if any(a.startswith(("high_null_rate", "missing_required")) for a in anomalies):
                return TruthGateVerdict(
                    passed=False,
                    action="QUARANTINE_DROP",
                    reason="DATA_CONTRACT_VIOLATION",
                    shannon_entropy=entropy,
                    null_rate=null_rate,
                    sanitized_text=sanitized,
                    prompt_injections_neutralized=inj_count,
                    anomalies=anomalies,
                )

        return TruthGateVerdict(
            passed=True,
            action="ACCEPT",
            reason="CLEAN_VERIFIED_RECORD",
            shannon_entropy=entropy,
            null_rate=null_rate,
            sanitized_text=sanitized,
            prompt_injections_neutralized=inj_count,
            anomalies=anomalies,
        )

