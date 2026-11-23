from __future__ import annotations





from dataclasses import dataclass





import logging

import re

from typing import Literal, Set

from pydantic import BaseModel

_logger = logging.getLogger(__name__)





@dataclass

class DriftReport:

    jaccard_similarity: float

    verdict: Literal["CLEAN", "HEAVY_HYDRATION", "CLOAKING_DETECTED"]

    ssr_token_count: int

    csr_token_count: int





class DualEngineSSRCSRDriftAuditor:

    """Computes Jaccard token similarity between raw HTTP SSR payload and hydrated CSR DOM to detect bot cloaking."""





    _TOKEN_RE = re.compile(r"[a-z0-9_-]+")





    def __init__(self) -> None:

        self._ready = True





    def tokenize(self, html_or_text: str) -> Set[str]:

        # [AI_SLOT_START: TOKENIZE_DOM_CORPUS]

        if not html_or_text:

            return set()

        stripped = re.sub(
            r"<(script|style|noscript)[^>]*>.*?</\1>",
            " ",
            html_or_text,
            flags=re.DOTALL | re.IGNORECASE,
        )

        cleaned = re.sub(r"<[^>]+>", " ", stripped)

        return set(re.findall(r"[^\W_]+", cleaned.lower(), flags=re.UNICODE))

        # [AI_SLOT_END: TOKENIZE_DOM_CORPUS]





    def audit_drift(self, ssr_html: str, csr_dom: str) -> DriftReport:

        # [AI_SLOT_START: AUDIT_JACCARD_SSR_CSR_DRIFT]

        t_ssr = self.tokenize(ssr_html)

        t_csr = self.tokenize(csr_dom)

        if not t_ssr and not t_csr:

            return DriftReport(

                jaccard_similarity=1.0,

                verdict="CLEAN",

                ssr_token_count=0,

                csr_token_count=0,

            )





        inter = len(t_ssr & t_csr)

        union = len(t_ssr | t_csr)

        jaccard = (inter / float(union)) if union > 0 else 1.0

        recall_ssr = (inter / float(len(t_ssr))) if t_ssr else 1.0





        if jaccard >= 0.70:

            verdict: Literal["CLEAN", "HEAVY_HYDRATION", "CLOAKING_DETECTED"] = "CLEAN"

        elif jaccard >= 0.25 or (len(t_ssr) >= 3 and recall_ssr >= 0.70):

            verdict = "HEAVY_HYDRATION"

        else:

            verdict = "CLOAKING_DETECTED"





        return DriftReport(

            jaccard_similarity=jaccard,

            verdict=verdict,

            ssr_token_count=len(t_ssr),

            csr_token_count=len(t_csr),

        )

        # [AI_SLOT_END: AUDIT_JACCARD_SSR_CSR_DRIFT]
