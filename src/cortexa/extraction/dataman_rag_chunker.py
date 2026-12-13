from __future__ import annotations





from dataclasses import dataclass, field

import logging

import math
import re

from typing import Any, Dict, List, Optional, Sequence

_logger = logging.getLogger(__name__)









@dataclass

class SemanticRAGChunk:

    chunk_id: str

    heading_breadcrumb: str

    content: str

    token_count: int









def dataman_sampling_probabilities(quality_scores: Sequence[float], temperature: float = 0.5) -> List[float]:

    """Implements Equation (5) of DataMan (ICLR 2025, arXiv:2502.19363): P(d_i | tau) = softmax(q_i / tau)."""

    # [AI_SLOT_START: DATAMAN_EQ5_SOFTMAX_TEMPERATURE_SAMPLER]

    if not quality_scores:

        return []

    tau = max(1e-4, float(temperature))

    scaled = [float(q) / tau for q in quality_scores]

    max_s = max(scaled)

    exps = [math.exp(s - max_s) for s in scaled]

    total = sum(exps)

    return [max(0.0, min(1.0, float(e) / total)) for e in exps] if total > 0.0 else [1.0 / float(len(quality_scores))] * len(quality_scores)

    # [AI_SLOT_END: DATAMAN_EQ5_SOFTMAX_TEMPERATURE_SAMPLER]









class DataQuarantineGate:

    """Quarantines silent HTTP 200 soft-blocks ('verify you are a human') and $0.00 poisoned price records."""





    _SOFT_BLOCK_TOKENS = (
        "verify you are a human",
        "pardon our interruption",
        "unusual traffic",
        "cf-turnstile",
        "just a moment...",
        "_cf_chl_opt",
        "challenge-platform",
        "attention required! | cloudflare",
    )





    def __init__(self, min_chars: int = 32) -> None:

        self.min_chars = min_chars





    def evaluate_payload(self, body: str, price_value: float | None = None, status_code: int = 200) -> tuple[bool, str]:

        # [AI_SLOT_START: QUARANTINE_SOFT_BLOCK_AND_POISON_GATE]

        if status_code in (401, 403, 429, 503):

            return (False, "HTTP_CHALLENGE_STATUS")

        low = (body or "").strip().lower()

        if len(low) < self.min_chars:

            return (False, "EMPTY_OR_SHELL_RESPONSE")

        if any(tok in low for tok in self._SOFT_BLOCK_TOKENS):

            return (False, "SILENT_SOFT_BLOCK_DETECTED")

        if price_value is not None and price_value <= 0.0:

            return (False, "POISONED_ZERO_PRICE")

        return (True, "CLEAN_VERIFIED")

        # [AI_SLOT_END: QUARANTINE_SOFT_BLOCK_AND_POISON_GATE]









class HierarchicalRAGChunker:

    """Chunks Markdown while preserving H1 > H2 > H3 hierarchical heading breadcrumbs in every chunk."""





    def __init__(self, max_tokens: int = 60) -> None:

        self.max_tokens = max(10, int(max_tokens))





    def chunk_markdown(self, markdown_text: str) -> List[SemanticRAGChunk]:

        # [AI_SLOT_START: HIERARCHICAL_BREADCRUMB_RAG_CHUNKER]

        if not markdown_text or not markdown_text.strip():

            return []

        h_stack: dict[int, str] = {}

        chunks: List[SemanticRAGChunk] = []

        buf: List[str] = []

        in_code_block = False





        def _current_breadcrumb() -> str:

            parts = [h_stack[k] for k in sorted(h_stack.keys())]

            return " > ".join(parts) if parts else "Root"





        def _flush() -> None:

            if not buf:

                return

            body = " ".join(buf).strip()

            bc = _current_breadcrumb()

            full_text = f"[{bc}] {body}"

            chunks.append(

                SemanticRAGChunk(

                    chunk_id=f"chunk_{len(chunks) + 1}",

                    heading_breadcrumb=bc,

                    content=full_text,

                    token_count=len(full_text.split()),

                )

            )

            buf.clear()





        for raw_line in markdown_text.splitlines():

            line = raw_line.strip()

            if not line:

                continue

            if line.startswith("```") or line.startswith("~~~"):

                in_code_block = not in_code_block

                buf.append(line)

                continue

            if not in_code_block:

                m = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", line)

                if m:

                    _flush()

                    level = len(m.group(1))

                    raw_title = m.group(2).strip()

                    title = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", raw_title).strip()

                    for deeper in [k for k in list(h_stack.keys()) if k >= level]:

                        del h_stack[deeper]

                    h_stack[level] = title

                    continue

            line_toks = len(line.split())

            cur_toks = sum(len(x.split()) for x in buf)

            if cur_toks + line_toks > self.max_tokens and buf:

                _flush()

            buf.append(line)

        _flush()

        return chunks

        # [AI_SLOT_END: HIERARCHICAL_BREADCRUMB_RAG_CHUNKER]


from collections import Counter
@dataclass

class QuarantineVerdict:

    passed: bool

    action: str  # "ACCEPT" | "RETRY_HIGHER_TIER" | "ROTATE_PROXY_AND_RETRY" | "QUARANTINE_DROP"

    reason: str

    shannon_entropy: float

    null_rate: float = 0.0

    anomalies: List[str] = field(default_factory=list)

class Veil_DataQuarantineGate:

    """Evaluates HTTP responses and extracted records for soft-blocks and data poisoning."""

    _SOFT_BLOCK_PHRASES = (

        "please enable javascript",

        "enable cookies to continue",

        "pardon our interruption",

        "unusual traffic from your computer",

        "verify you are a human",

        "cf-turnstile",

        "g-recaptcha",

        "h-captcha",

        "access to this page has been denied",

        "bot detection",

    )

    def __init__(

        self,

        min_entropy_bits: float = 3.2,

        min_body_chars: int = 64,

        max_null_rate: float = 0.5,

    ) -> None:

        self.min_entropy_bits = min_entropy_bits

        self.min_body_chars = min_body_chars

        self.max_null_rate = max_null_rate

    @staticmethod

    def compute_shannon_entropy(text: str) -> float:

        if not text:

            return 0.0

        counts = Counter(text)

        n = len(text)

        return round(-sum((c / n) * math.log2(c / n) for c in counts.values()), 4)

    def inspect(

        self,

        status_code: int,

        body_text: str,

        extracted_record: Optional[Dict[str, Any]] = None,

        required_fields: Optional[List[str]] = None,

        positive_numeric_fields: Optional[List[str]] = None,

    ) -> QuarantineVerdict:

        anomalies: List[str] = []

        entropy = self.compute_shannon_entropy(body_text)

        # 1. Explicit HTTP block codes

        if status_code in (403, 429, 503):

            return QuarantineVerdict(

                passed=False,

                action="ROTATE_PROXY_AND_RETRY",

                reason=f"HTTP_{status_code}_BLOCK",

                shannon_entropy=entropy,

                anomalies=[f"status_code={status_code}"],

            )

        # 2. Soft-block phrase detection on 200 OK pages

        body_lower = (body_text or "").lower()

        for phrase in self._SOFT_BLOCK_PHRASES:

            if phrase in body_lower and len(body_text) < 12000:

                anomalies.append(f"soft_block_phrase:{phrase}")

                return QuarantineVerdict(

                    passed=False,

                    action="RETRY_HIGHER_TIER",

                    reason="SILENT_SOFT_BLOCK_DETECTED",

                    shannon_entropy=entropy,

                    anomalies=anomalies,

                )

        # 3. Empty shell / low Shannon entropy check

        if len((body_text or "").strip()) < self.min_body_chars or entropy < self.min_entropy_bits:

            anomalies.append(f"low_entropy_or_length(len={len(body_text)},entropy={entropy})")

            return QuarantineVerdict(

                passed=False,

                action="RETRY_HIGHER_TIER",

                reason="EMPTY_OR_LOW_ENTROPY_SHELL",

                shannon_entropy=entropy,

                anomalies=anomalies,

            )

        # 4. Extracted record data contract validation

        null_rate = 0.0

        if extracted_record is not None:

            total_fields = max(1, len(extracted_record))

            null_count = sum(

                1 for v in extracted_record.values() if v is None or str(v).strip() == ""

            )

            null_rate = round(null_count / total_fields, 3)

            if null_rate > self.max_null_rate:

                anomalies.append(f"high_null_rate={null_rate}")

            for req in required_fields or ():

                req_val = extracted_record.get(req)

                if (
                    req not in extracted_record
                    or req_val is None
                    or (isinstance(req_val, str) and req_val.strip() == "")
                    or (isinstance(req_val, (list, dict, set, tuple)) and len(req_val) == 0)
                ):

                    anomalies.append(f"missing_required_field:{req}")

            for num_field in positive_numeric_fields or ():

                raw_val = extracted_record.get(num_field)

                if raw_val is not None:

                    cleaned = "".join(ch for ch in str(raw_val) if ch.isdigit() or ch in ".-")

                    try:

                        val_f = float(cleaned)

                        if val_f <= 0.0:

                            anomalies.append(f"non_positive_value:{num_field}={val_f}")

                    except ValueError:

                        anomalies.append(f"invalid_numeric:{num_field}={raw_val}")

            if anomalies:

                return QuarantineVerdict(

                    passed=False,

                    action="QUARANTINE_DROP",

                    reason="DATA_CONTRACT_VIOLATION",

                    shannon_entropy=entropy,

                    null_rate=null_rate,

                    anomalies=anomalies,

                )

        return QuarantineVerdict(

            passed=True,

            action="ACCEPT",

            reason="CLEAN_VERIFIED_RECORD",

            shannon_entropy=entropy,

            null_rate=null_rate,

        )
