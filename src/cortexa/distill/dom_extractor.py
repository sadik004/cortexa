"""Dual-Mode Balanced-Depth HTML & DOM Container Record Extractor."""
from __future__ import annotations

from decimal import Decimal
import re
from typing import Any, Dict, List, Optional, Tuple

from cortexa.distill.normalizer import clean_text, parse_price, resolve_url


_ATTRS_TAG_PART = r"""(?:"[^"]*"|'[^']*'|[^'">])*"""


class HybridDOMRecordExtractor:
    """Extracts repeating structured records from nested HTML containers with balanced depth tracking."""

    VOID_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})

    @staticmethod
    def parse_attrs(attr_str: str) -> Dict[str, str]:
        """Extract key-value attribute mapping from opening HTML tag attributes."""
        out: Dict[str, str] = {}
        for m in re.finditer(r"""([a-zA-Z0-9_:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", attr_str or ""):
            k = m.group(1).lower()
            if m.group(2) is not None:
                v = m.group(2)
            elif m.group(3) is not None:
                v = m.group(3)
            else:
                v = m.group(4) or ""
            out[k] = v
        return out

    @classmethod
    def find_all_elements(cls, html_str: str, selector: str) -> List[Tuple[str, Dict[str, str], str]]:
        """Find elements matching selector using balanced tag depth tracking."""
        sel = selector.strip()
        tag_m = re.match(r"^([a-zA-Z0-9]+)", sel)
        id_m = re.search(r"#([a-zA-Z0-9_-]+)", sel)
        cls_m = re.search(r"\.([a-zA-Z0-9_-]+)", sel)
        target_tag = tag_m.group(1).lower() if tag_m else None

        matches: List[Tuple[str, Dict[str, str], str]] = []
        open_re = re.compile(rf"<([a-zA-Z0-9]+)\b({_ATTRS_TAG_PART})>")
        for m in open_re.finditer(html_str or ""):
            t_lower = m.group(1).lower()
            if target_tag and t_lower != target_tag:
                continue
            attrs_raw = m.group(2)
            attrs = cls.parse_attrs(attrs_raw)
            if id_m and attrs.get("id") != id_m.group(1):
                continue
            if cls_m and cls_m.group(1) not in attrs.get("class", "").split():
                continue
            if t_lower in cls.VOID_TAGS or attrs_raw.rstrip().endswith("/"):
                matches.append((t_lower, attrs, ""))
                continue

            depth = 1
            pos = m.end()
            inner_end = len(html_str)
            tok_re = re.compile(rf"<(/?){re.escape(t_lower)}\b{_ATTRS_TAG_PART}>", re.IGNORECASE)
            for tm in tok_re.finditer(html_str, pos):
                if tm.group(1) == "/":
                    depth -= 1
                    if depth == 0:
                        inner_end = tm.start()
                        break
                elif not tm.group(0).rstrip().endswith("/>"):
                    depth += 1
            matches.append((t_lower, attrs, html_str[m.end():inner_end]))
        return matches

    @staticmethod
    def strip_tags(html_fragment: str) -> str:
        """Strip all HTML tags and collapse whitespace."""
        return clean_text(re.sub(rf"</?[a-zA-Z0-9]+{_ATTRS_TAG_PART}>|<[^>]+>", " ", html_fragment or ""))

    def extract_records(
        self,
        html_str: str,
        item_selector: str,
        field_selectors: Dict[str, str],
        base_url: str = "https://localhost",
    ) -> List[Dict[str, Any]]:
        """Extract structured record dictionary list from repeating cards."""
        cards = self.find_all_elements(html_str, item_selector)
        records: List[Dict[str, Any]] = []
        for _, _, inner_html in cards:
            rec: Dict[str, Any] = {}
            for fname, fsel in field_selectors.items():
                attr_name: Optional[str] = None
                if "@" in fsel:
                    sub_sel, attr_name = fsel.split("@", 1)
                else:
                    sub_sel = fsel
                sub_hits = self.find_all_elements(inner_html, sub_sel)
                if not sub_hits:
                    rec[fname] = None
                    continue
                _, sub_attrs, sub_inner = sub_hits[0]
                if attr_name == "href":
                    rec[fname] = resolve_url(base_url, sub_attrs.get("href", ""))
                elif attr_name == "price":
                    p = parse_price(self.strip_tags(sub_inner))
                    rec[fname] = Decimal(p) if p is not None else None
                elif attr_name:
                    rec[fname] = clean_text(sub_attrs.get(attr_name, ""))
                else:
                    rec[fname] = self.strip_tags(sub_inner)
            records.append(rec)
        return records

