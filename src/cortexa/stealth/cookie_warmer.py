from __future__ import annotations

from dataclasses import dataclass
import random
from typing import List, Optional
from urllib.parse import urlparse


@dataclass(frozen=True)
class WarmupHop:
    step_index: int
    url: str
    referer: str
    dwell_ms: float


@dataclass(frozen=True)
class ProfileTrustStatus:
    profile_id: str
    organic_hops: int
    cookie_age_seconds: float
    trust_score: float
    is_warmed: bool


class CookieWarmupScheduler:
    """Plans organic referral chains and evaluates browser profile cookie trust maturity prior to target acquisition."""

    def __init__(self, seed: int = 42, fallback_path: str = "/about") -> None:
        self._rng = random.Random(seed)
        fp = (fallback_path or "/").strip()
        self.fallback_path = fp if fp.startswith("/") else f"/{fp}"

    def build_warmup_plan(
        self, target_url: str, fallback_path: Optional[str] = None
    ) -> List[WarmupHop]:
        parsed = urlparse(target_url)
        origin = f"{parsed.scheme or 'https'}://{parsed.netloc}"
        path_segments = [s for s in (parsed.path or "").split("/") if s]

        fp = self.fallback_path if fallback_path is None else (
            fallback_path.strip() if fallback_path.strip().startswith("/") else f"/{fallback_path.strip()}"
        )
        urls: List[str] = [f"{origin}/"]
        if len(path_segments) >= 2:
            urls.append(f"{origin}/{path_segments[0]}/")
        else:
            urls.append(f"{origin}{fp}")
        urls.append(target_url)

        hops: List[WarmupHop] = []
        prev_url = ""
        for idx, u in enumerate(urls):
            dwell = round(self._rng.uniform(1400.0, 3200.0), 1)
            hops.append(
                WarmupHop(
                    step_index=idx,
                    url=u,
                    referer=prev_url,
                    dwell_ms=dwell,
                )
            )
            prev_url = u
        return hops

    @staticmethod
    def evaluate_trust(
        profile_id: str, organic_hops: int, cookie_age_seconds: float
    ) -> ProfileTrustStatus:
        hops = max(0, int(organic_hops))
        age = max(0.0, float(cookie_age_seconds))
        age_factor = min(1.0, age / 300.0)
        score = round(min(1.0, 0.25 + (0.15 * hops) + (0.30 * age_factor)), 4)
        warmed = (score >= 0.75) and (hops >= 2)
        return ProfileTrustStatus(
            profile_id=profile_id,
            organic_hops=hops,
            cookie_age_seconds=age,
            trust_score=score,
            is_warmed=warmed,
        )
