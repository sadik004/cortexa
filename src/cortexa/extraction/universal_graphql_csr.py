"""Universal GraphQL Deep Engine, SSR-vs-CSR Drift Detector & NLP Action Compiler."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Dict, List, Sequence


TOKEN_RE = re.compile(r"[A-Za-z0-9]{2,}")
SUGGESTION_RE = re.compile(
    r'Did you mean\s+([`"\\\'\w,\s\?]+)\??', re.IGNORECASE
)
ACTION_VERBS = (
    r"go\s+to|open|visit|navigate|type|enter|input|click|press|tap|scroll|extract|scrape"
)
SPLIT_STEP_RE = re.compile(
    rf"\b(?:and\s+then|then|after\s+that)\b|[;\n,]|(?:\band\b(?=\s+(?:{ACTION_VERBS})\b))",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CSRDriftVerdict:
    drift_score: float
    ssr_token_count: int
    csr_token_count: int
    requires_browser: bool
    missing_in_ssr_sample: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class UniversalBrowserStep:
    action: str  # "NAVIGATE" | "CLICK" | "TYPE" | "SCROLL" | "WAIT" | "EXTRACT"
    target: str = ""
    value: str = ""


class UniversalGraphQLAndCSREngine:
    """Domain-agnostic GraphQL query analyzer, field suggestion recovery, SSR/CSR drift detector, and natural instruction step compiler."""

    @staticmethod
    def calculate_graphql_depth(query: str) -> int:
        no_strings = re.sub(r'"(?:\\.|[^"\\])*"', '""', query or "")
        no_comments = re.sub(r"#[^\n]*", "", no_strings)
        depth = 0
        max_depth = 0
        for ch in no_comments:
            if ch == "{":
                depth += 1
                if depth > max_depth:
                    max_depth = depth
            elif ch == "}":
                depth = max(0, depth - 1)
        return max_depth

    @staticmethod
    def build_aliased_batch_query(
        operation_name: str,
        field_name: str,
        ids: Sequence[str],
        subfields: Sequence[str] = ("id", "title"),
    ) -> str:
        sel = " ".join(subfields)
        parts: List[str] = []
        for idx, item_id in enumerate(ids):
            safe_id = str(item_id).replace('"', '\\"')
            parts.append(f'item_{idx}: {field_name}(id: "{safe_id}") {{ {sel} }}')
        body = " ".join(parts)
        return f"query {operation_name} {{ {body} }}"

    @staticmethod
    def extract_clairvoyance_suggestions(error_messages: Sequence[str]) -> List[str]:
        recovered: List[str] = []
        for msg in error_messages:
            cleaned = msg.replace('\\"', '"')
            for match in SUGGESTION_RE.finditer(cleaned):
                raw_block = match.group(1)
                candidates = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", raw_block)
                for cand in candidates:
                    if cand.lower() not in ("or", "did", "you", "mean"):
                        recovered.append(cand)
        return sorted(set(recovered))

    @staticmethod
    def analyze_ssr_csr_drift(
        ssr_html: str, csr_html: str, browser_threshold: float = 0.35
    ) -> CSRDriftVerdict:
        ssr_clean = re.sub(r"<[^>]+>", " ", ssr_html or "")
        csr_clean = re.sub(r"<[^>]+>", " ", csr_html or "")
        ssr_tokens = {t.lower() for t in TOKEN_RE.findall(ssr_clean)}
        csr_tokens = {t.lower() for t in TOKEN_RE.findall(csr_clean)}
        union_len = len(ssr_tokens | csr_tokens)
        if union_len == 0:
            drift = 0.0
        else:
            overlap = len(ssr_tokens & csr_tokens) / float(union_len)
            drift = round(1.0 - overlap, 4)
        missing = sorted(csr_tokens - ssr_tokens)[:15]
        return CSRDriftVerdict(
            drift_score=drift,
            ssr_token_count=len(ssr_tokens),
            csr_token_count=len(csr_tokens),
            requires_browser=(drift >= browser_threshold),
            missing_in_ssr_sample=missing,
        )

    @staticmethod
    def compile_natural_instruction(instruction: str) -> List[UniversalBrowserStep]:
        steps: List[UniversalBrowserStep] = []
        clauses = [c.strip() for c in SPLIT_STEP_RE.split(instruction or "") if c.strip()]
        for clause in clauses:
            url_m = re.search(r"https?://[^\s'\"]+", clause, re.IGNORECASE)
            if url_m and any(k in clause.lower() for k in ("go to", "open", "visit", "navigate")):
                steps.append(UniversalBrowserStep(action="NAVIGATE", target=url_m.group(0)))
                continue
            type_m = re.search(
                r"(?:type|enter|input)\s+['\"]([^'\"]+)['\"](?:\s+(?:into|in)\s+['\"]?([^'\"]+)['\"]?)?",
                clause,
                re.IGNORECASE,
            )
            if type_m:
                steps.append(
                    UniversalBrowserStep(
                        action="TYPE",
                        value=type_m.group(1).strip(),
                        target=(type_m.group(2) or "input").strip(),
                    )
                )
                continue
            click_m = re.search(
                r"(?:click|press|tap)\s+(?:on\s+)?(?:the\s+)?['\"]?([^'\"]+)['\"]?",
                clause,
                re.IGNORECASE,
            )
            if click_m:
                steps.append(
                    UniversalBrowserStep(action="CLICK", target=click_m.group(1).strip())
                )
                continue
            if "scroll" in clause.lower():
                steps.append(UniversalBrowserStep(action="SCROLL", target="window"))
                continue
            if "extract" in clause.lower() or "scrape" in clause.lower():
                steps.append(UniversalBrowserStep(action="EXTRACT", target="document"))
        return steps

