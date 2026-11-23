"""HtmlRAG (arXiv:2411.02959) Lossless Structural Compressor & Token-Budgeted Block-Tree Pruner."""
from __future__ import annotations


from dataclasses import dataclass, field
from html.parser import HTMLParser
import re
from typing import Dict, List, Optional, Tuple




_SHADOW_TEMPLATE_RE = re.compile(
    r"""<template[^>]+shadowroot(?:mode)?=["']?(?:open|closed)["']?[^>]*>(.*?)</template>""",
    re.IGNORECASE | re.DOTALL,
)
_IFRAME_SRCDOC_RE = re.compile(
    r"""<iframe[^>]+srcdoc=["'](.*?)["'][^>]*>\s*</iframe>""",
    re.IGNORECASE | re.DOTALL,
)
_EMPTY_TAG_RE = re.compile(
    r"<(div|span|p|section|article|aside|nav|header|footer)\b[^>]*>\s*</\1>",
    re.IGNORECASE,
)
_SINGLE_NESTED_RE = re.compile(
    r"<(div|span|section)\b[^>]*>\s*(<\1\b[^>]*>.*?</\1>)\s*</\1>",
    re.IGNORECASE | re.DOTALL,
)




@dataclass
class DOMBlockNode:
    block_id: int
    tag: str
    text: str
    token_estimate: int
    is_interactive: bool = False
    score: float = 0.0




@dataclass
class BlockTreePruneResult:
    simplified_html: str
    kept_blocks: List[DOMBlockNode] = field(default_factory=list)
    shadow_or_iframes_flattened: int = 0
    original_tokens: int = 0
    pruned_tokens: int = 0
    compression_ratio: float = 0.0
    saved_flops_ratio: float = 0.0




class _SimpleBlockParser(HTMLParser):
    _SKIP = frozenset({"script", "style", "noscript", "svg", "head"})
    _INTERACTIVE = frozenset({"a", "button", "input", "select", "textarea"})
    _BOILERPLATE = frozenset({"nav", "footer", "aside"})


    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_boilerplate = 0
        self.blocks: List[DOMBlockNode] = []
        self._seq = 0
        self._cur_tag = "div"
        self._cur_interactive = False
        self._cur_buf: List[str] = []


    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if self._skip_depth > 0 or t in self._SKIP:
            self._skip_depth += 1
            return
        if t in self._BOILERPLATE:
            self._in_boilerplate += 1
        if t in ("p", "h1", "h2", "h3", "li", "tr", "article", "section", "div", "button", "a"):
            self._flush()
            self._cur_tag = "nav" if self._in_boilerplate > 0 else t
            self._cur_interactive = t in self._INTERACTIVE


    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            cleaned = " ".join(data.split())
            if cleaned:
                self._cur_buf.append(cleaned)


    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if t in self._BOILERPLATE and self._in_boilerplate > 0:
            self._in_boilerplate -= 1
        if t in ("p", "h1", "h2", "h3", "li", "tr", "article", "section", "div", "button", "a"):
            self._flush()


    def _flush(self) -> None:
        txt = " ".join(self._cur_buf).strip()
        if txt:
            self._seq += 1
            toks = max(1, len(txt.split()))
            self.blocks.append(DOMBlockNode(self._seq, self._cur_tag, txt, toks, self._cur_interactive))
        self._cur_buf = []
        self._cur_interactive = False




class HtmlRAGBlockTreePruner:
    """Flattens shadow/iframe markup, performs lossless structural compression, and prunes blocks by token budget."""


    @staticmethod
    def flatten_shadow_and_iframes(html: str) -> Tuple[str, int]:
        if not html:
            return ("", 0)
        count = 0


        def _sh(m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            return f'<div data-shadow-root="flattened">{m.group(1)}</div>'


        def _if(m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            unesc = m.group(1).replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
            return f'<div data-iframe-srcdoc="flattened">{unesc}</div>'


        out = _SHADOW_TEMPLATE_RE.sub(_sh, html)
        out = _IFRAME_SRCDOC_RE.sub(_if, out)
        return (out, count)


    @staticmethod
    def lossless_compress(html: str) -> str:
        compressed = html or ""
        for _ in range(4):
            prev = compressed
            compressed = _EMPTY_TAG_RE.sub("", compressed)
            compressed = _SINGLE_NESTED_RE.sub(r"\2", compressed)
            if compressed == prev:
                break
        return compressed.strip()


    def prune(self, html: str, query: str = "", token_budget: int = 120) -> BlockTreePruneResult:
        # [AI_SLOT_START: EXECUTE_HTMLRAG_BLOCK_TREE_PRUNING]
        flat_html, flat_count = self.flatten_shadow_and_iframes(html)
        comp_html = self.lossless_compress(flat_html)
        parser = _SimpleBlockParser()
        parser.feed(comp_html)
        parser._flush()


        q_terms = set(re.findall(r"[a-z0-9]{2,}", (query or "").lower()))
        orig_tokens = max(1, sum(b.token_estimate for b in parser.blocks))


        for blk in parser.blocks:
            words = set(re.findall(r"[a-z0-9]{2,}", blk.text.lower()))
            overlap = len(q_terms & words) * 3.0 if q_terms else 1.0
            tag_bonus = 2.0 if blk.tag in ("h1", "h2", "h3", "article") else (-2.0 if blk.tag == "nav" else 0.5)
            inter_bonus = 2.5 if blk.is_interactive else 0.0
            blk.score = round(overlap + tag_bonus + inter_bonus + min(2.0, blk.token_estimate / 15.0), 4)


        ranked = sorted(parser.blocks, key=lambda b: b.score, reverse=True)
        kept: List[DOMBlockNode] = []
        used_tokens = 0
        budget = max(5, int(token_budget))
        for blk in ranked:
            if used_tokens + blk.token_estimate <= budget or not kept:
                kept.append(blk)
                used_tokens += blk.token_estimate


        kept.sort(key=lambda b: b.block_id)
        simp_html = "\n".join(f"<{b.tag}>{b.text}</{b.tag}>" for b in kept)
        orig_tokens = max(orig_tokens, used_tokens, 1)
        comp_ratio = round(max(0.0, 1.0 - (used_tokens / orig_tokens)), 4)
        d_model = 4096.0
        flops_orig = (24.0 * d_model * d_model * orig_tokens) + (4.0 * d_model * orig_tokens * orig_tokens)
        flops_used = (24.0 * d_model * d_model * used_tokens) + (4.0 * d_model * used_tokens * used_tokens)
        flops_saved = round(max(0.0, min(1.0, 1.0 - (flops_used / max(1.0, flops_orig)))), 4)
        return BlockTreePruneResult(
            simplified_html=simp_html,
            kept_blocks=kept,
            shadow_or_iframes_flattened=flat_count,
            original_tokens=orig_tokens,
            pruned_tokens=used_tokens,
            compression_ratio=comp_ratio,
            saved_flops_ratio=flops_saved,
        )
        # [AI_SLOT_END: EXECUTE_HTMLRAG_BLOCK_TREE_PRUNING]
