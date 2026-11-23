"""Zero-Width Steganography Stripper, Unicode NFKC Normalizer & Audited PriceDecimal Parser."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import math
import re
from typing import Optional
import unicodedata
from urllib.parse import urljoin

RE_ZERO_WIDTH = re.compile(r"[\u200B-\u200D\uFEFF\u200E\u200F\u00AD]")
RE_CURRENCY_ANCHORED = re.compile(
    r"(?:[$€£¥₹]|USD|EUR|GBP|INR|BDT|JPY)\s*([-+]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?)",
    re.IGNORECASE,
)
RE_PRICE = re.compile(
    r"[-+]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?"
)


class PriceDecimal(Decimal):
    """Audited Decimal subclass comparing equal cleanly across Decimal and exact float values."""

    def __eq__(self, other: object) -> bool:
        if isinstance(other, float):
            if math.isnan(other) or math.isinf(other):
                return False
            return super().__eq__(Decimal(str(other)))
        return super().__eq__(other)

    def __hash__(self) -> int:
        return super().__hash__()


def remove_zero_width(text: str) -> str:
    if not text:
        return ""
    return RE_ZERO_WIDTH.sub("", text)


def clean_text(text: str, preserve_newlines: bool = False) -> str:
    """Strip zero-width characters, apply NFKC Unicode normalization, and collapse whitespace."""
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", remove_zero_width(text))
    s = s.replace("\u00a0", " ").replace("\u202f", " ")
    if preserve_newlines:
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.splitlines()]
        out: list[str] = []
        for ln in lines:
            if ln or (out and out[-1]):
                out.append(ln)
        return "\n".join(out).strip()
    return re.sub(r"\s+", " ", s).strip()


def parse_price(text: str) -> Optional[PriceDecimal]:
    """Parse numeric price token from text, anchoring currency symbols and South Asian digit groups."""
    if not text:
        return None
    cleaned = clean_text(text)
    m = RE_CURRENCY_ANCHORED.search(cleaned)
    raw_num = m.group(1) if m else None
    if not raw_num:
        m2 = RE_PRICE.search(cleaned)
        raw_num = m2.group(0) if m2 else None
    if not raw_num:
        return None
    raw_num = raw_num.replace(",", "")
    try:
        val = Decimal(raw_num)
        q_val = val.quantize(Decimal("0.0001")) if ("." in raw_num and len(raw_num.split(".")[1]) > 2) else val.quantize(Decimal("0.01"))
        return PriceDecimal(str(q_val))
    except (InvalidOperation, ValueError):
        return None


def resolve_url(base_url: str, href: str) -> str:
    """Resolve relative link against base URL with normalized href text."""
    if not href:
        return ""
    return urljoin(base_url, clean_text(href))

