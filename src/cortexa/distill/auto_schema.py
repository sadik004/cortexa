"""Dalvi Wrapper-Induction (arXiv:1103.2406) & 3-Tier Self-Healing Zero-LLM Schema Synthesizer."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import difflib
from html.parser import HTMLParser
import json
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class FieldExtractionRule:
    field_name: str
    tag: str
    attrs: Dict[str, str] = field(default_factory=dict)
    attr_target: Optional[str] = None
    json_ld_key: Optional[str] = None
    label_hint: Optional[str] = None


@dataclass
class SynthesizedTemplateSchema:
    domain_or_template_id: str
    rules: Dict[str, FieldExtractionRule] = field(default_factory=dict)
    version: int = 1

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, ensure_ascii=False)


@dataclass
class _FlatNode:
    tag: str
    attrs: Dict[str, str] = field(default_factory=dict)
    text: str = ""
    prev_text: str = ""


class _DOMScanner(HTMLParser):
    _VOID = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.nodes: List[_FlatNode] = []
        self.json_ld_blocks: List[Dict[str, Any]] = []
        self._stack: List[_FlatNode] = []
        self._in_ld = False
        self._ld_buf: List[str] = []
        self._last_text = ""

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        ad = {k.lower(): (v or "") for k, v in attrs if k}
        node = _FlatNode(tag=t, attrs=ad, prev_text=self._last_text)
        self.nodes.append(node)
        if t == "script" and "ld+json" in ad.get("type", "").lower():
            self._in_ld = True
            self._ld_buf = []
        if t not in self._VOID:
            self._stack.append(node)

    def handle_data(self, data: str) -> None:
        if self._in_ld:
            self._ld_buf.append(data)
        cleaned = " ".join(data.split())
        if cleaned and self._stack:
            cur = self._stack[-1]
            cur.text = f"{cur.text} {cleaned}".strip() if cur.text else cleaned

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "script" and self._in_ld:
            self._in_ld = False
            raw_ld = "".join(self._ld_buf).strip()
            if raw_ld.startswith(("{", "[")):
                try:
                    parsed = json.loads(raw_ld)
                    if isinstance(parsed, dict):
                        self.json_ld_blocks.append(parsed)
                    elif isinstance(parsed, list):
                        self.json_ld_blocks.extend(x for x in parsed if isinstance(x, dict))
                except (json.JSONDecodeError, ValueError):
                    self.json_ld_blocks.extend([])
        if self._stack:
            idx = len(self._stack) - 1
            while idx >= 0 and self._stack[idx].tag != t:
                idx -= 1
            if idx >= 0:
                while len(self._stack) > idx:
                    popped = self._stack.pop()
                    if popped.text:
                        self._last_text = popped.text


class AutoSchemaSynthesizer:
    """Induces reusable zero-LLM extraction schemas from a single sample HTML and heals across template drift."""

    STABLE_ATTR_PRIORITY = ("data-testid", "data-qa", "itemprop", "id", "name", "property", "aria-label", "class")

    def __init__(self) -> None:
        self._schemas: Dict[str, SynthesizedTemplateSchema] = {}

    @classmethod
    def _select_stable_attrs(cls, attrs: Dict[str, str]) -> Dict[str, str]:
        for key in cls.STABLE_ATTR_PRIORITY:
            if attrs.get(key):
                return {key: attrs[key]}
        return {}

    @staticmethod
    def _find_json_ld_key(blocks: List[Dict[str, Any]], target_val: str) -> Optional[str]:
        def _walk(obj: Any, prefix: str) -> Optional[str]:
            if isinstance(obj, dict):
                for k, v in obj.items():
                    key_path = f"{prefix}.{k}" if prefix else str(k)
                    if isinstance(v, (dict, list)):
                        hit = _walk(v, key_path)
                        if hit is not None:
                            return hit
                    elif str(v).strip() == target_val:
                        return key_path
            elif isinstance(obj, list):
                for idx, item in enumerate(obj):
                    key_path = f"{prefix}.{idx}" if prefix else str(idx)
                    if isinstance(item, (dict, list)):
                        hit = _walk(item, key_path)
                        if hit is not None:
                            return hit
                    elif str(item).strip() == target_val:
                        return key_path
            return None

        for b in blocks:
            hit = _walk(b, "")
            if hit is not None:
                return hit
        return None

    @staticmethod
    def _resolve_json_ld_path(block: Dict[str, Any], dotted_key: str) -> Optional[str]:
        curr: Any = block
        for part in dotted_key.split("."):
            if isinstance(curr, dict) and part in curr:
                curr = curr[part]
            elif isinstance(curr, list) and part.isdigit() and int(part) < len(curr):
                curr = curr[int(part)]
            else:
                return None
        if curr is None or isinstance(curr, (dict, list)):
            return None
        return str(curr)

    def learn_from_sample(
        self,
        domain_or_template_id: str,
        sample_html: str,
        sample_target_values: Dict[str, str],
    ) -> SynthesizedTemplateSchema:
        """Induce extraction rules from a single HTML sample and target values."""
        scanner = _DOMScanner()
        scanner.feed(sample_html or "")
        rules: Dict[str, FieldExtractionRule] = {}

        for fname, exp in sample_target_values.items():
            target = " ".join(str(exp).split()).strip()
            if not target:
                continue
            ld_key = self._find_json_ld_key(scanner.json_ld_blocks, target)
            best_node: Optional[_FlatNode] = None
            best_attr_target: Optional[str] = None

            for node in scanner.nodes:
                if node.tag in ("script", "style", "html", "body", "head"):
                    continue
                if node.text == target:
                    best_node = node
                    best_attr_target = None
                    break
                for ak, av in node.attrs.items():
                    if av.strip() == target and ak in ("content", "value", "href", "data-price"):
                        best_node = node
                        best_attr_target = ak
                        break
                if best_node is not None:
                    break

            if best_node is not None:
                rules[fname] = FieldExtractionRule(
                    field_name=fname,
                    tag=best_node.tag,
                    attrs=self._select_stable_attrs(best_node.attrs),
                    attr_target=best_attr_target,
                    json_ld_key=ld_key,
                    label_hint=best_node.prev_text or fname,
                )
            elif ld_key is not None:
                rules[fname] = FieldExtractionRule(field_name=fname, tag="script", json_ld_key=ld_key, label_hint=fname)

        schema = SynthesizedTemplateSchema(domain_or_template_id=domain_or_template_id, rules=rules)
        self._schemas[domain_or_template_id] = schema
        return schema

    def extract_with_schema(self, html: str, schema: SynthesizedTemplateSchema) -> Dict[str, Optional[str]]:
        """Extract fields using 3-tier cascade: Pinned attrs -> JSON-LD -> Fuzzy label hint."""
        scanner = _DOMScanner()
        scanner.feed(html or "")
        out: Dict[str, Optional[str]] = {}

        for fname, rule in schema.rules.items():
            val: Optional[str] = None
            if rule.attrs:
                for node in scanner.nodes:
                    if node.tag == rule.tag and all(node.attrs.get(k) == v for k, v in rule.attrs.items()):
                        val = node.attrs.get(rule.attr_target) if rule.attr_target else node.text
                        if val:
                            break
            if not val and rule.json_ld_key:
                for b in scanner.json_ld_blocks:
                    resolved = self._resolve_json_ld_path(b, rule.json_ld_key)
                    if resolved is not None:
                        val = resolved
                        break
            if not val and rule.label_hint:
                best_sim = 0.0
                for node in scanner.nodes:
                    if not node.text or not node.prev_text:
                        continue
                    sim = difflib.SequenceMatcher(None, rule.label_hint.lower(), node.prev_text.lower()).ratio()
                    if sim > best_sim and sim >= 0.65:
                        best_sim = sim
                        val = node.text
            out[fname] = val
        return out
