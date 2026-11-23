from __future__ import annotations





from dataclasses import dataclass

import re

from typing import List, Literal, Optional

from urllib.parse import unquote

from pydantic import BaseModel





@dataclass

class SearchResultItem:

    title: str

    url: str

    snippet: str

    rank: int

    is_sponsored: bool = False





class SelfHealingSearchEngineAbstraction:

    """Unmasks SERP redirect URLs and filters sponsored ads into rank-ordered organic results."""





    def __init__(self) -> None:

        self._ready = True





    def clean_serp_url(self, raw_url: str) -> str:

        # [AI_SLOT_START: CLEAN_SERP_REDIRECT_URL]

        if not raw_url:

            return ""

        # Google SERP redirect: /url?q=https://... or google.com/url?...

        if raw_url.startswith("/url?") or "google.com/url?" in raw_url:

            for token in ("?q=", "&q=", "?url=", "&url="):

                if token in raw_url:

                    extracted = raw_url.split(token, 1)[1].split("&", 1)[0]

                    return unquote(extracted) if "%" in extracted else extracted



        # DuckDuckGo SERP redirect: duckduckgo.com/l/?uddg=https%3A%2F%2F...

        if "duckduckgo.com/l/?" in raw_url and "uddg=" in raw_url:

            token = "uddg="

            extracted = raw_url.split(token, 1)[1].split("&", 1)[0]

            return unquote(extracted) if "%" in extracted else extracted



        # Bing SERP redirect: bing.com/ck/a?...&u=a1aHR0cHM6Ly9...

        if "bing.com/ck/a?" in raw_url and "&u=" in raw_url:

            extracted = raw_url.split("&u=", 1)[1].split("&", 1)[0]

            # Decode u-token if base64 encoded with prefix a1

            if extracted.startswith("a1"):

                import base64

                b64 = extracted[2:] + "=="

                try:

                    decoded = base64.urlsafe_b64decode(b64).decode("utf-8", errors="ignore")

                    if decoded.startswith("http"):

                        return decoded

                except (ValueError, Exception) as err:

                    decoded = ""

            return unquote(extracted) if "%" in extracted else extracted



        return raw_url

        # [AI_SLOT_END: CLEAN_SERP_REDIRECT_URL]



    def clean_google_url(self, raw_url: str) -> str:

        """Canonical Google SERP unmasker delegating to universal clean_serp_url."""

        return self.clean_serp_url(raw_url)





    def parse_organic_results(self, items: List[dict[str, str]]) -> List[SearchResultItem]:

        # [AI_SLOT_START: PARSE_ORGANIC_SERP_RESULTS]

        if not items:

            return []

        organic: List[SearchResultItem] = []

        rank = 1

        for raw in items:

            sponsored_flag = str(raw.get("sponsored", "false")).strip().lower() in ("true", "1", "yes", "ad")

            if sponsored_flag:

                continue

            clean_u = self.clean_google_url(raw.get("url", ""))

            organic.append(

                SearchResultItem(

                    title=raw.get("title", ""),

                    url=clean_u,

                    snippet=raw.get("snippet", ""),

                    rank=rank,

                    is_sponsored=False,

                )

            )

            rank += 1

        return organic

        # [AI_SLOT_END: PARSE_ORGANIC_SERP_RESULTS]





class SEOMiningIntelligenceSuite:

    """Unabridged SEO/AEO/GEO Mining Suite: Google Suggest A-Z drilldown, PAA tree miner, SERP Cannibalization Jaccard & AI Overview (SGE) auditor."""





    def __init__(self) -> None:

        self._ready = True





    @staticmethod

    def expand_alphabet_queries(seed_query: str) -> List[str]:

        base = seed_query.strip()

        return [f"{base} {chr(c)}" for c in range(ord("a"), ord("z") + 1)]





    @staticmethod

    def evaluate_serp_cannibalization(urls_query_a: List[str], urls_query_b: List[str], threshold: float = 0.40) -> dict[str, float | str]:

        set_a = {u.strip().rstrip("/").lower() for u in urls_query_a if u.strip()}

        set_b = {u.strip().rstrip("/").lower() for u in urls_query_b if u.strip()}

        if not set_a or not set_b:

            return {"jaccard_overlap": 0.0, "directive": "SPLIT"}

        inter = len(set_a & set_b)

        union = len(set_a | set_b)

        jaccard = inter / float(union) if union > 0 else 0.0

        # Dice-Sorensen coefficient: 2 * |A and B| / (|A| + |B|)

        dice = (2.0 * inter) / (len(set_a) + len(set_b)) if (len(set_a) + len(set_b)) > 0 else 0.0

        # Overlap coefficient (Szymkiewicz-Simpson): |A and B| / min(|A|, |B|)

        min_len = min(len(set_a), len(set_b))

        overlap_coeff = inter / float(min_len) if min_len > 0 else 0.0



        return {

            "jaccard_overlap": round(jaccard, 4),

            "dice_sorensen": round(dice, 4),

            "overlap_coefficient": round(overlap_coeff, 4),

            "directive": "MERGE_CANONICAL" if jaccard >= threshold else "SPLIT",

        }





    @staticmethod

    def audit_ai_overview_citations(aio_text: str, citations: List[str], target_brand: str) -> dict[str, object]:

        brand_low = target_brand.strip().lower()

        mentioned = brand_low in (aio_text or "").lower()

        cited_rank = -1

        for idx, url in enumerate(citations, 1):

            if brand_low in url.lower():

                cited_rank = idx

                break

        return {

            "aio_present": bool(aio_text.strip()),

            "brand_mentioned": mentioned,

            "brand_citation_rank": cited_rank,

            "total_citations": len(citations),

        }
