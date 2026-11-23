# File: E:\Cortexa\src\cortexa\knowledge\topological_dom_graph.py
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class TopologicalNodeSignature:
    tag: str
    ancestry_tags: Tuple[str, ...]        # e.g. ("html", "body", "main", "div", "button")
    sibling_index: int                    # 0-based index among same-tag siblings
    semantic_attrs: Dict[str, str] = field(default_factory=dict)  # role, type, name, aria-label
    text_hint: str = ""
    structural_hash: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class _DOMParser(HTMLParser):
    VOID_TAGS = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }
    SEMANTIC_KEYS = ("role", "type", "name", "aria-label")

    def __init__(self) -> None:
        super().__init__()
        self.stack: List[Dict[str, Any]] = []
        self.sibling_counters: List[Dict[str, int]] = [{}]
        self.nodes: List[Tuple[TopologicalNodeSignature, str]] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        tag_l = tag.lower()
        curr_depth = len(self.stack)
        while len(self.sibling_counters) <= curr_depth:
            self.sibling_counters.append({})

        counts = self.sibling_counters[curr_depth]
        sib_idx = counts.get(tag_l, 0)
        counts[tag_l] = sib_idx + 1

        ancestry = tuple([str(t["tag"]) for t in self.stack] + [tag_l])
        sem_attrs = {
            k.lower(): str(v)
            for k, v in attrs
            if k.lower() in self.SEMANTIC_KEYS and v is not None
        }

        entry = {
            "tag": tag_l,
            "ancestry": ancestry,
            "sibling_index": sib_idx,
            "semantic_attrs": sem_attrs,
            "text_chunks": [],
        }

        if tag_l in self.VOID_TAGS:
            struct_str = f"{ancestry}:{sib_idx}:{tuple(sorted(sem_attrs.items()))}"
            shash = hashlib.sha256(struct_str.encode()).hexdigest()[:16]
            sig = TopologicalNodeSignature(
                tag=tag_l,
                ancestry_tags=ancestry,
                sibling_index=sib_idx,
                semantic_attrs=sem_attrs,
                text_hint="",
                structural_hash=shash,
            )
            self.nodes.append((sig, ""))
        else:
            self.stack.append(entry)
            if len(self.sibling_counters) <= len(self.stack):
                self.sibling_counters.append({})
            else:
                self.sibling_counters[len(self.stack)] = {}

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if not self.stack:
            return
        idx = len(self.stack) - 1
        while idx >= 0 and self.stack[idx]["tag"] != tag_l:
            idx -= 1
        if idx >= 0:
            while len(self.stack) > idx:
                popped = self.stack.pop()
                inner_text = " ".join("".join(popped["text_chunks"]).split())
                struct_str = f"{popped['ancestry']}:{popped['sibling_index']}:{tuple(sorted(popped['semantic_attrs'].items()))}"
                shash = hashlib.sha256(struct_str.encode()).hexdigest()[:16]
                sig = TopologicalNodeSignature(
                    tag=popped["tag"],
                    ancestry_tags=popped["ancestry"],
                    sibling_index=popped["sibling_index"],
                    semantic_attrs=popped["semantic_attrs"],
                    text_hint=inner_text[:64],
                    structural_hash=shash,
                )
                self.nodes.append((sig, inner_text))

    def handle_data(self, data: str) -> None:
        if not data:
            return
        for item in self.stack:
            item["text_chunks"].append(data)

    def close(self) -> None:
        super().close()
        while self.stack:
            popped = self.stack.pop()
            inner_text = " ".join("".join(popped["text_chunks"]).split())
            struct_str = f"{popped['ancestry']}:{popped['sibling_index']}:{tuple(sorted(popped['semantic_attrs'].items()))}"
            shash = hashlib.sha256(struct_str.encode()).hexdigest()[:16]
            sig = TopologicalNodeSignature(
                tag=popped["tag"],
                ancestry_tags=popped["ancestry"],
                sibling_index=popped["sibling_index"],
                semantic_attrs=popped["semantic_attrs"],
                text_hint=inner_text[:64],
                structural_hash=shash,
            )
            self.nodes.append((sig, inner_text))


class TopologicalDOMGraph:
    """Class-immune DOM tree indexer that relocates elements when CSS classes/IDs are randomized."""

    SEMANTIC_KEYS = ("role", "type", "name", "aria-label")
    _NUM_SKELETON_RE = re.compile(r"[0-9.,]+")

    @classmethod
    def _same_numeric_format(cls, a: str, b: str) -> bool:
        if not (any(ch.isdigit() for ch in a) and any(ch.isdigit() for ch in b)):
            return False
        skel_a = cls._NUM_SKELETON_RE.sub("#", a.strip())
        skel_b = cls._NUM_SKELETON_RE.sub("#", b.strip())
        return skel_a == skel_b and bool(skel_a)

    def index_html(self, html: str) -> List[Tuple[TopologicalNodeSignature, str]]:
        parser = _DOMParser()
        parser.feed(html)
        parser.close()
        return parser.nodes

    def build_signature_for_text(
        self,
        html: str,
        target_text: str,
        tag: Optional[str] = None,
    ) -> Optional[TopologicalNodeSignature]:
        target = target_text.strip()
        tag_lower = tag.lower() if tag else None
        for sig, text in self.index_html(html):
            if text.strip() == target:
                if tag_lower is None or sig.tag == tag_lower:
                    return sig
        return None

    def relocate_in_mutated_dom(
        self,
        mutated_html: str,
        reference_sig: TopologicalNodeSignature,
    ) -> Optional[Dict[str, Any]]:
        candidates = self.index_html(mutated_html)
        best_node: Optional[TopologicalNodeSignature] = None
        best_score = -1.0
        best_text = ""

        for sig, text in candidates:
            if sig.tag != reference_sig.tag:
                continue
            score = 0.0
            if sig.ancestry_tags == reference_sig.ancestry_tags:
                score += 0.50
            if sig.sibling_index == reference_sig.sibling_index:
                score += 0.25
            if reference_sig.semantic_attrs and sig.semantic_attrs == reference_sig.semantic_attrs:
                score += 0.25
            ref_hint = (reference_sig.text_hint or "").strip().lower()
            if ref_hint:
                cand_txt = text.strip().lower()
                if cand_txt == ref_hint:
                    score += 0.40
                elif ref_hint in cand_txt or cand_txt in ref_hint:
                    score += 0.20
                elif self._same_numeric_format(ref_hint, cand_txt):
                    score += 0.20
                else:
                    score -= 0.45

            score = min(1.0, score)
            if score > best_score:
                best_score = score
                best_node = sig
                best_text = text

        if best_node is not None and best_score >= 0.70:
            return {
                "tag": best_node.tag,
                "text": best_text,
                "confidence": round(best_score, 4),
                "nth_path": "/".join(best_node.ancestry_tags),
            }
        return None

