from __future__ import annotations





from dataclasses import dataclass

import re

from typing import Dict, List

from pydantic import BaseModel





@dataclass

class DeobfuscateReport:

    inlined_strings_count: int

    dead_branches_removed: int

    cleaned_code: str





class JavaScriptASTDeobfuscator:

    """Inlines hex string-table lookups and strips opaque false/zero dead branches from obfuscated JS."""





    _LOOKUP_RE = re.compile(r"([A-Za-z_$][A-Za-z0-9_$]*)\(\s*['\"](0x[0-9a-fA-F]+)['\"]\s*\)")

    _DEAD_BRANCH_WITH_ELSE_RE = re.compile(r"if\s*\(\s*(?:false|0|!1|!true)\s*\)\s*\{([^{}]*)\}\s*else\s*\{([^{}]*)\}")

    _DEAD_BRANCH_RE = re.compile(r"if\s*\(\s*(?:false|0|!1|!true)\s*\)\s*\{[^{}]*\}\s*")

    _CONCAT_STR_RE = re.compile(r"""(['"])([^'"\\]*(?:\\.[^'"\\]*)*)\1\s*\+\s*\1([^'"\\]*(?:\\.[^'"\\]*)*)\1""")





    def __init__(self) -> None:

        self._ready = True





    def inline_string_lookups(self, code: str, lookup_dict: Dict[str, str]) -> tuple[str, int]:

        # [AI_SLOT_START: INLINE_HEX_STRING_LOOKUPS]

        if not code or not lookup_dict:

            return (code, 0)

        count = 0





        def _replacer(match: re.Match[str]) -> str:

            nonlocal count

            key = match.group(2)

            if key in lookup_dict:

                count += 1

                escaped = (
                    lookup_dict[key]
                    .replace("\\", "\\\\")
                    .replace("'", "\\'")
                    .replace("\n", "\\n")
                    .replace("\r", "\\r")
                )

                return f"'{escaped}'"

            return match.group(0)





        updated = self._LOOKUP_RE.sub(_replacer, code)

        for _ in range(8):

            folded = self._CONCAT_STR_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}{m.group(1)}", updated)

            if folded == updated:

                break

            updated = folded

        return (updated, count)

        # [AI_SLOT_END: INLINE_HEX_STRING_LOOKUPS]





    def eliminate_dead_code(self, code: str) -> tuple[str, int]:

        # [AI_SLOT_START: ELIMINATE_OPAQUE_DEAD_CODE]

        if not code:

            return ("", 0)

        cleaned = code

        removed = 0

        for _ in range(16):

            cleaned_else, r_else = self._DEAD_BRANCH_WITH_ELSE_RE.subn(lambda m: m.group(2).strip(), cleaned)

            cleaned_plain, r_plain = self._DEAD_BRANCH_RE.subn("", cleaned_else)

            step_removed = r_else + r_plain

            removed += step_removed

            cleaned = cleaned_plain

            if step_removed == 0:

                break

        return (cleaned.strip(), removed)

        # [AI_SLOT_END: ELIMINATE_OPAQUE_DEAD_CODE]





class NLPIntentParser:

    """Deterministic zero-LLM natural language browser command compiler."""





    _URL_RE = re.compile(r"https?://[^\s,]+", re.IGNORECASE)

    _WAIT_RE = re.compile(r"(?:wait|pause|sleep)\s*(?:for\s*)?(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds)?", re.IGNORECASE)

    _SCROLL_RE = re.compile(r"(?:scroll|swipe)\s*(?:down|up)?\s*(?:by\s*)?(\d+)?", re.IGNORECASE)





    def __init__(self) -> None:

        self._ready = True





    def parse_instructions(self, prompt: str) -> List[dict[str, str | float]]:

        actions: List[dict[str, str | float]] = []

        clauses = [c.strip() for c in re.split(r"(?:,|then|and then|;)", prompt) if c.strip()]

        for clause in clauses:

            low = clause.lower()

            url_m = self._URL_RE.search(clause)

            if url_m and any(k in low for k in ("go to", "navigate", "open", "visit", "http")):

                actions.append({"action": "NAVIGATE", "target": url_m.group(0), "description": clause})

            elif "scroll" in low or "swipe" in low:

                sm = self._SCROLL_RE.search(clause)

                px = float(sm.group(1)) if (sm and sm.group(1)) else 400.0

                actions.append({"action": "SCROLL", "value": px, "description": clause})

            elif any(k in low for k in ("wait", "pause", "sleep")):

                wm = self._WAIT_RE.search(clause)

                val = float(wm.group(1)) if wm else 1.0

                unit = (wm.group(2) or "s").lower() if wm else "s"

                ms = val if unit == "ms" else val * 1000.0

                actions.append({"action": "PAUSE", "delay_ms": ms, "description": clause})

            elif any(k in low for k in ("type", "enter", "write", "input")):

                actions.append({"action": "TYPE", "description": clause})

            elif any(k in low for k in ("click", "press", "tap")):

                actions.append({"action": "CLICK", "description": clause})

            elif "extract" in low or "scrape" in low:

                actions.append({"action": "EXTRACT", "description": clause})

        return actions
