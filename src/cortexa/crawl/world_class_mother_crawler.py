from __future__ import annotations





from dataclasses import dataclass

import heapq

import logging

import re

from typing import Dict, List, Optional

_logger = logging.getLogger(__name__)









@dataclass

class Craw4LLMPriorityItem:

    neg_priority: float

    seq: int

    url: str

    depth: int

    priority_score: float









class UITraceTelemetryVerifier:

    """Implements arXiv:2605.14786 & DataDome arXiv:2406.07647 Appendix C human UI-trace behavioral audit."""





    def __init__(self) -> None:

        self._ready = True





    @staticmethod

    def verify_ui_trace(

        total_clicks: int,

        pre_move_clicks: int,

        scroll_events: int,

        avg_frame_ms: float = 16.67,

    ) -> dict[str, float | bool]:

        # [AI_SLOT_START: VERIFY_UI_TRACE_TELEMETRY_RATIOS]

        raw_clicks = max(0, int(total_clicks))

        raw_pre_move = max(0, int(pre_move_clicks))

        raw_scrolls = max(0, int(scroll_events))

        if raw_clicks == 0:

            teleport_ratio = 0.0

            scroll_to_click = float(raw_scrolls)

            is_human = (raw_scrolls > 0) and (6.0 <= avg_frame_ms <= 35.0)

        else:

            teleport_ratio = max(0.0, float(raw_clicks - raw_pre_move) / float(raw_clicks))

            scroll_to_click = float(raw_scrolls) / float(raw_clicks)

            is_human = (teleport_ratio == 0.0) and (scroll_to_click >= 0.5) and (6.0 <= avg_frame_ms <= 35.0)

        return {

            "is_human_trace": is_human,

            "teleport_click_ratio": round(teleport_ratio, 4),

            "scroll_to_click_ratio": round(scroll_to_click, 4),

            "avg_frame_ms": round(avg_frame_ms, 2),

        }

        # [AI_SLOT_END: VERIFY_UI_TRACE_TELEMETRY_RATIOS]









class AdaptiveSchemaSynthesizer:

    r"""Learn-Once, Extract-Forever Zero-LLM Wrapper Induction synthesizer from E:\behavioral-playwright\src\veil\extraction\auto_schema.py."""





    def __init__(self) -> None:

        self.learned_rules: Dict[str, re.Pattern[str]] = {}





    def induce_rule_from_sample(self, field_name: str, sample_html: str, sample_value: str) -> bool:

        # [AI_SLOT_START: INDUCE_ZERO_LLM_WRAPPER_RULE]

        escaped_val = re.escape(sample_value.strip())

        m = re.search(rf"(<[a-zA-Z0-9]+[^>]*>(?:\s*<[a-zA-Z0-9]+[^>]*>.*?<\/[a-zA-Z0-9]+>)?)\s*{escaped_val}\s*(</[a-zA-Z0-9]+>)", sample_html, re.DOTALL)

        if not m:

            m = re.search(rf"(</?[a-zA-Z0-9]+[^>]*>)\s*{escaped_val}\s*(</?[a-zA-Z0-9]+>)", sample_html)

        if not m:

            return False

        open_tag = re.escape(m.group(1))

        close_tag = re.escape(m.group(2))

        self.learned_rules[field_name] = re.compile(rf"{open_tag}\s*(.*?)\s*{close_tag}", re.DOTALL)

        return True

        # [AI_SLOT_END: INDUCE_ZERO_LLM_WRAPPER_RULE]





    def extract_fast(self, html: str) -> Dict[str, Optional[str]]:

        out: Dict[str, Optional[str]] = {}

        for fname, pat in self.learned_rules.items():

            m = pat.search(html)

            if m:

                val = m.group(1).strip()

                val = re.sub(r"<[^>]+>", "", val).strip()

                out[fname] = val

            else:

                out[fname] = None

        return out









class WorldClassMotherCrawler:

    """Craw4LLM (arXiv:2502.13347v3) priority-driven Mother Crawler combining BM25 anchor relevance, parent quality & auto-schema."""





    def __init__(self, w_query: float = 0.55, w_parent: float = 0.35, w_depth: float = 0.10) -> None:

        self.w_query = w_query

        self.w_parent = w_parent

        self.w_depth = w_depth

        self._heap: List[tuple[float, int, Craw4LLMPriorityItem]] = []

        self._seq = 0

        self.ui_verifier = UITraceTelemetryVerifier()

        self.schema_synthesizer = AdaptiveSchemaSynthesizer()





    def compute_craw4llm_priority(self, url: str, anchor_text: str, query: str, parent_quality: float, depth: int) -> float:

        # [AI_SLOT_START: COMPUTE_CRAW4LLM_PRIORITY_SCORE]

        q_tokens = [t.lower() for t in re.findall(r"[a-zA-Z0-9]+", query)]

        haystack_tokens = re.findall(r"[a-zA-Z0-9]+", f"{url} {anchor_text}".lower())

        if q_tokens:

            tf_counts: Dict[str, int] = {}

            for ht in haystack_tokens:

                tf_counts[ht] = tf_counts.get(ht, 0) + 1

            bm25_proxy = sum(

                (tf_counts.get(t, 0) * 2.2) / (tf_counts.get(t, 0) + 1.2)

                for t in set(q_tokens)

                if tf_counts.get(t, 0) > 0

            ) / float(len(set(q_tokens)))

        else:

            bm25_proxy = 0.5

        score = (self.w_query * bm25_proxy) + (self.w_parent * float(parent_quality)) - (self.w_depth * float(depth))

        return round(score, 6)

        # [AI_SLOT_END: COMPUTE_CRAW4LLM_PRIORITY_SCORE]





    def push_url(self, url: str, anchor_text: str, query: str, parent_quality: float = 0.8, depth: int = 0) -> Craw4LLMPriorityItem:

        p = self.compute_craw4llm_priority(url, anchor_text, query, parent_quality, depth)

        self._seq += 1

        item = Craw4LLMPriorityItem(neg_priority=-p, seq=self._seq, url=url, depth=depth, priority_score=p)

        heapq.heappush(self._heap, (item.neg_priority, item.seq, item))

        return item





    def pop_highest_priority(self) -> Optional[Craw4LLMPriorityItem]:

        if not self._heap:

            return None

        return heapq.heappop(self._heap)[2]

from cortexa.crawler.mapper import InstantSiteMapper as SiteMapper, MappedUrl
