"""Boilerplate, CSS Honeypot, and HTML Table-to-Fit-Markdown Distiller."""
from __future__ import annotations


from dataclasses import dataclass
from html.parser import HTMLParser
import re
from typing import Dict, List, Optional, Tuple




@dataclass(frozen=True)
class DistilledMarkdown:
    raw_markdown: str
    fit_markdown: str
    raw_char_count: int
    fit_char_count: int
    token_reduction_pct: float
    tables_extracted: int
    honeypots_stripped: int




_HONEYPOT_STYLE_RE = re.compile(
    r"(display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:\.0+)?(?![0-9.])|font-size\s*:\s*0(?:\.0+)?(?:px|em|rem|pt|%)?(?![0-9.]))",
    re.IGNORECASE,
)




class _FitMarkdownHTMLParser(HTMLParser):
    _VOID = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})
    _SKIP = frozenset({"script", "style", "noscript", "svg", "canvas", "iframe", "head"})
    _BOILERPLATE = frozenset({"nav", "footer", "aside", "header"})


    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._boilerplate_depth = 0
        self._honeypot_depth = 0
        self._skip_stack: List[str] = []
        self._boilerplate_stack: List[str] = []
        self._honeypot_stack: List[str] = []
        self.honeypots_stripped = 0
        self.tables_extracted = 0
        self.raw_blocks: List[str] = []
        self.fit_blocks: List[str] = []
        self._cur_buf: List[str] = []
        self._cur_prefix = ""
        self._in_table = False
        self._table_rows: List[List[str]] = []
        self._cur_row: List[str] = []
        self._cur_cell: List[str] = []


    @staticmethod
    def _is_honeypot(attrs: Dict[str, str]) -> bool:
        if "hidden" in attrs or attrs.get("aria-hidden", "").lower() == "true":
            return True
        style = attrs.get("style", "")
        if style and _HONEYPOT_STYLE_RE.search(style):
            return True
        if attrs.get("width") == "0" or attrs.get("height") == "0":
            return True
        cls_id = f"{attrs.get('class', '')} {attrs.get('id', '')}".lower()
        return any(tok in cls_id for tok in ("honeypot", "trap", "cookie-banner", "gdpr-modal"))


    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        is_void = t in self._VOID
        attr_d = {k.lower(): (v or "") for k, v in attrs if k}


        if self._skip_depth > 0 or t in self._SKIP:
            if not is_void:
                self._skip_stack.append(t)
                self._skip_depth = len(self._skip_stack)
            return
        if self._honeypot_depth > 0 or self._is_honeypot(attr_d):
            if self._honeypot_depth == 0:
                self.honeypots_stripped += 1
            if not is_void:
                self._honeypot_stack.append(t)
                self._honeypot_depth = len(self._honeypot_stack)
            return
        if self._boilerplate_depth > 0 or t in self._BOILERPLATE:
            if self._boilerplate_depth == 0:
                self._flush_block(is_boilerplate=False)
            if not is_void and t in self._BOILERPLATE:
                self._boilerplate_stack.append(t)
                self._boilerplate_depth = len(self._boilerplate_stack)


        if t == "table":
            self._flush_block(is_boilerplate=(self._boilerplate_depth > 0))
            self._in_table = True
            self._table_rows = []
        elif t == "tr" and self._in_table:
            self._cur_row = []
        elif t in ("td", "th") and self._in_table:
            self._cur_cell = []
        elif t in ("h1", "h2", "h3", "h4"):
            self._flush_block(is_boilerplate=(self._boilerplate_depth > 0))
            self._cur_prefix = "#" * int(t[1]) + " "
        elif t == "li":
            self._flush_block(is_boilerplate=(self._boilerplate_depth > 0))
            self._cur_prefix = "- "
        elif t in ("p", "div", "section", "article"):
            self._flush_block(is_boilerplate=(self._boilerplate_depth > 0))


    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0 or self._honeypot_depth > 0:
            return
        cleaned = " ".join(data.split())
        if not cleaned:
            return
        if self._in_table:
            self._cur_cell.append(cleaned)
        else:
            self._cur_buf.append(cleaned)


    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        is_void = t in self._VOID
        if self._skip_depth > 0:
            if not is_void and t in self._skip_stack:
                while self._skip_stack and self._skip_stack.pop() != t:
                    pass
                self._skip_depth = len(self._skip_stack)
            return
        if self._honeypot_depth > 0:
            if not is_void and t in self._honeypot_stack:
                while self._honeypot_stack and self._honeypot_stack.pop() != t:
                    pass
                self._honeypot_depth = len(self._honeypot_stack)
            return


        was_bp = self._boilerplate_depth > 0
        if t in self._BOILERPLATE and t in self._boilerplate_stack:
            self._flush_block(is_boilerplate=True)
            while self._boilerplate_stack and self._boilerplate_stack.pop() != t:
                pass
            self._boilerplate_depth = len(self._boilerplate_stack)
            return


        if t in ("td", "th") and self._in_table:
            self._cur_row.append(" ".join(self._cur_cell).strip())
            self._cur_cell = []
        elif t == "tr" and self._in_table:
            if self._cur_row:
                self._table_rows.append(self._cur_row)
            self._cur_row = []
        elif t == "table" and self._in_table:
            self._in_table = False
            if self._table_rows:
                self.tables_extracted += 1
                md_table = self._render_table(self._table_rows)
                self.raw_blocks.append(md_table)
                if not was_bp:
                    self.fit_blocks.append(md_table)
            self._table_rows = []
        elif t in ("h1", "h2", "h3", "h4", "li", "p", "div", "section", "article"):
            self._flush_block(is_boilerplate=was_bp)


    @staticmethod
    def _render_table(rows: List[List[str]]) -> str:
        cols = max(len(r) for r in rows)
        norm = [r + [""] * (cols - len(r)) for r in rows]
        lines = ["| " + " | ".join(norm[0]) + " |", "| " + " | ".join(["---"] * cols) + " |"]
        for r in norm[1:]:
            lines.append("| " + " | ".join(r) + " |")
        return "\n".join(lines)


    def _flush_block(self, is_boilerplate: bool) -> None:
        txt = " ".join(self._cur_buf).strip()
        if txt:
            line = f"{self._cur_prefix}{txt}"
            self.raw_blocks.append(line)
            if not is_boilerplate:
                self.fit_blocks.append(line)
        self._cur_buf = []
        self._cur_prefix = ""




class FitMarkdownDistiller:
    """Distills raw HTML into honeypot-free, table-preserving Fit-Markdown."""


    def distill(self, html: str) -> DistilledMarkdown:
        # [AI_SLOT_START: DISTILL_HTML_TO_FIT_MARKDOWN]
        parser = _FitMarkdownHTMLParser()
        parser.feed(html or "")
        parser._flush_block(is_boilerplate=(parser._boilerplate_depth > 0))
        raw_md = "\n\n".join(parser.raw_blocks).strip()
        fit_md = "\n\n".join(parser.fit_blocks).strip()
        raw_len = len(html or "")
        fit_len = len(fit_md)
        reduction = round(max(0.0, (1.0 - (fit_len / max(1, raw_len))) * 100.0), 2)
        return DistilledMarkdown(
            raw_markdown=raw_md,
            fit_markdown=fit_md,
            raw_char_count=raw_len,
            fit_char_count=fit_len,
            token_reduction_pct=reduction,
            tables_extracted=parser.tables_extracted,
            honeypots_stripped=parser.honeypots_stripped,
        )
        # [AI_SLOT_END: DISTILL_HTML_TO_FIT_MARKDOWN]
