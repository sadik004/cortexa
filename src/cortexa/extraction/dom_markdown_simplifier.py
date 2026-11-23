from __future__ import annotations





from dataclasses import dataclass

from html.parser import HTMLParser

import re

from typing import Dict, List, Optional, Tuple





@dataclass

class SimplifiedMarkdownReport:

    markdown: str

    raw_char_count: int

    markdown_char_count: int

    token_reduction_pct: float

    boilerplate_nodes_removed: int

    honeypots_removed: int





class _DOMMarkdownParser(HTMLParser):

    _VOID_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})

    _STRIP_TAGS = frozenset({"script", "style", "noscript", "svg", "canvas", "iframe", "nav", "footer", "aside"})

    _HONEYPOT_RE = re.compile(
        r"(display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:\.0+)?(?![0-9.])|font-size\s*:\s*0(?:\.0+)?(?:px|em|rem|pt|%)?(?![0-9.]))",
        re.IGNORECASE,
    )





    def __init__(self) -> None:

        super().__init__(convert_charrefs=True)

        self._strip_depth = 0

        self._honeypot_depth = 0

        self._strip_stack: List[str] = []

        self._honeypot_stack: List[str] = []

        self.boilerplate_removed = 0

        self.honeypots_removed = 0

        self.blocks: List[str] = []

        self._buf: List[str] = []

        self._prefix = ""

        self._href: Optional[str] = None

        self._link_buf: List[str] = []





    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:

        t = tag.lower()

        is_void = t in self._VOID_TAGS

        attr_map: Dict[str, str] = {k.lower(): (v or "") for k, v in attrs if k}





        if self._strip_depth > 0 or t in self._STRIP_TAGS:

            if self._strip_depth == 0:

                self.boilerplate_removed += 1

            if not is_void:

                self._strip_stack.append(t)

                self._strip_depth = len(self._strip_stack)

            return





        style = attr_map.get("style", "")

        if self._honeypot_depth > 0 or "hidden" in attr_map or attr_map.get("aria-hidden") == "true" or (style and self._HONEYPOT_RE.search(style)):

            if self._honeypot_depth == 0:

                self.honeypots_removed += 1

            if not is_void:

                self._honeypot_stack.append(t)

                self._honeypot_depth = len(self._honeypot_stack)

            return





        if t in ("h1", "h2", "h3", "h4", "h5", "h6"):

            self._flush()

            self._prefix = ("#" * int(t[1])) + " "

        elif t in ("p", "div", "section", "article"):

            self._flush()

        elif t == "li":

            self._flush()

            self._prefix = "- "

        elif t == "a":

            self._href = attr_map.get("href", "")

            self._link_buf = []





    def handle_data(self, data: str) -> None:

        if self._strip_depth > 0 or self._honeypot_depth > 0:

            return

        clean = " ".join(data.split())

        if not clean:

            return

        if self._href is not None:

            self._link_buf.append(clean)

        else:

            self._buf.append(clean)





    def handle_endtag(self, tag: str) -> None:

        t = tag.lower()

        if self._strip_depth > 0:

            if t not in self._VOID_TAGS and t in self._strip_stack:

                while self._strip_stack and self._strip_stack.pop() != t:

                    pass

                self._strip_depth = len(self._strip_stack)

            return

        if self._honeypot_depth > 0:

            if t not in self._VOID_TAGS and t in self._honeypot_stack:

                while self._honeypot_stack and self._honeypot_stack.pop() != t:

                    pass

                self._honeypot_depth = len(self._honeypot_stack)

            return

        if t == "a" and self._href is not None:

            ltxt = " ".join(self._link_buf).strip()

            if ltxt:

                self._buf.append(f"[{ltxt}]({self._href})" if self._href else ltxt)

            self._href = None

            self._link_buf = []

            return

        if t in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "div", "section", "article"):

            self._flush()





    def _flush(self) -> None:

        txt = " ".join(self._buf).strip()

        if txt:

            self.blocks.append(f"{self._prefix}{txt}")

        self._buf = []

        self._prefix = ""





class DOMToMarkdownSimplifier:

    """Firecrawl-style Patch 9 DOM-to-Markdown distiller stripping boilerplate/honeypots to save LLM tokens."""





    def __init__(self) -> None:

        self._ready = True





    def simplify(self, raw_html: str) -> SimplifiedMarkdownReport:

        # [AI_SLOT_START: FIRECRAWL_STYLE_DOM_TO_MARKDOWN_SIMPLIFIER]

        if not raw_html or not raw_html.strip():

            return SimplifiedMarkdownReport(

                markdown="",

                raw_char_count=0,

                markdown_char_count=0,

                token_reduction_pct=0.0,

                boilerplate_nodes_removed=0,

                honeypots_removed=0,

            )

        parser = _DOMMarkdownParser()

        parser.feed(raw_html)

        parser._flush()

        nl = chr(10) + chr(10)

        md = nl.join(parser.blocks).strip()

        raw_len = len(raw_html)

        md_len = len(md)

        reduction = round(max(0.0, (1.0 - (md_len / float(raw_len))) * 100.0), 2)

        return SimplifiedMarkdownReport(

            markdown=md,

            raw_char_count=raw_len,

            markdown_char_count=md_len,

            token_reduction_pct=reduction,

            boilerplate_nodes_removed=parser.boilerplate_removed,

            honeypots_removed=parser.honeypots_removed,

        )

        # [AI_SLOT_END: FIRECRAWL_STYLE_DOM_TO_MARKDOWN_SIMPLIFIER]
