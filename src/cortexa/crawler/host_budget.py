"""Host-Aware ICC1 & Sample-Then-Deepen Crawl Budget Allocator (arXiv:2610.13321v1)."""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Dict, List, Sequence
from urllib.parse import urlparse


def compute_host_quality_density(scores: Sequence[float], quality_threshold: float = 0.5) -> float:
    if not scores:
        return 0.0
    hq = sum(1 for s in scores if float(s) >= quality_threshold)
    return round(hq / len(scores), 6)


def compute_shrout_fleiss_icc1(host_scores: Dict[str, Sequence[float]]) -> float:
    # [AI_SLOT_START: COMPUTE_SHROUT_FLEISS_ANOVA_ICC1]
    groups = [list(vals) for vals in host_scores.values() if len(vals) >= 2]
    k_hosts = len(groups)
    n_total = sum(len(g) for g in groups)
    if k_hosts < 2 or n_total <= k_hosts:
        return 0.0

    grand_mean = sum(sum(g) for g in groups) / n_total
    ss_between = sum(len(g) * ((sum(g) / len(g)) - grand_mean) ** 2 for g in groups)
    ss_within = 0.0
    for g in groups:
        g_mean = sum(g) / len(g)
        ss_within += sum((x - g_mean) ** 2 for x in g)

    msb = ss_between / (k_hosts - 1)
    msw = ss_within / (n_total - k_hosts)
    sum_n_sq = sum(len(g) ** 2 for g in groups)
    n_0 = (n_total - (sum_n_sq / n_total)) / (k_hosts - 1)
    if n_0 <= 0.0:
        return 0.0

    sigma_b = max(0.0, (msb - msw) / n_0)
    sigma_w = max(0.0, msw)
    denom = sigma_b + sigma_w
    return round(sigma_b / denom, 6) if denom > 1e-12 else 0.0
    # [AI_SLOT_END: COMPUTE_SHROUT_FLEISS_ANOVA_ICC1]


def spearman_brown_reliability(m_bar: float, icc1: float) -> float:
    if float(m_bar) <= 1.0 and float(icc1) > 1.0:
        m_bar, icc1 = icc1, m_bar
    if m_bar <= 0.0 or icc1 <= 0.0:
        return 0.0
    icc_c = min(1.0, max(0.0, float(icc1)))
    denom = 1.0 + (float(m_bar) - 1.0) * icc_c
    return round((float(m_bar) * icc_c) / denom, 6) if denom > 1e-12 else 0.0


@dataclass
class HostBudgetState:
    host: str
    known_urls: int = 0
    fetched_pages: int = 0
    page_scores: List[float] = field(default_factory=list)
    quality_density: float = 0.0
    smoothed_quality: float = 0.5
    allocated_max_depth_pages: int = 3
    phase: str = "PROBING"  # "PROBING" | "DEEPENING" | "CAPPED"


class SampleThenDeepenAllocator:
    """Implements the Sample-Then-Deepen host crawl policy (arXiv:2610.13321v1 §4.3 & §4.4)."""

    def __init__(
        self,
        probe_sample_size: int = 3,
        min_host_pages: int = 3,
        max_host_pages: int = 100,
        quality_threshold: float = 0.5,
        prior_weight: float = 1.0,
        prior_mean: float = 0.4,
    ) -> None:
        self.probe_sample_size = max(1, int(probe_sample_size))
        self.min_host_pages = max(1, int(min_host_pages))
        self.max_host_pages = max(self.min_host_pages, int(max_host_pages))
        self.quality_threshold = float(quality_threshold)
        self.prior_weight = float(prior_weight)
        self.prior_mean = float(prior_mean)
        self._hosts: Dict[str, HostBudgetState] = {}

    @staticmethod
    def _normalize_host(url_or_host: str) -> str:
        if "://" in url_or_host:
            return (urlparse(url_or_host).hostname or url_or_host).lower()
        return url_or_host.lower().strip()

    def register_known_urls(self, url_or_host: str, count: int = 1) -> HostBudgetState:
        host = self._normalize_host(url_or_host)
        st = self._hosts.setdefault(host, HostBudgetState(host=host, allocated_max_depth_pages=self.probe_sample_size))
        st.known_urls += max(0, int(count))
        return st

    def record_page_quality(self, url_or_host: str, quality_score: float) -> HostBudgetState:
        # [AI_SLOT_START: RECORD_HOST_QUALITY_AND_SCALE_BUDGET]
        host = self._normalize_host(url_or_host)
        st = self._hosts.setdefault(host, HostBudgetState(host=host, allocated_max_depth_pages=self.probe_sample_size))
        clamped = min(1.0, max(0.0, float(quality_score)))
        st.fetched_pages += 1
        st.page_scores.append(clamped)
        st.quality_density = compute_host_quality_density(st.page_scores, self.quality_threshold)

        hq_hits = sum(1 for s in st.page_scores if s >= self.quality_threshold)
        st.smoothed_quality = round(
            (hq_hits + self.prior_weight * self.prior_mean) / (len(st.page_scores) + self.prior_weight),
            6,
        )

        if st.fetched_pages >= self.probe_sample_size:
            if st.quality_density >= self.quality_threshold:
                st.phase = "DEEPENING"
                span = self.max_host_pages - self.min_host_pages
                st.allocated_max_depth_pages = self.min_host_pages + int(round(span * (st.smoothed_quality ** 1.25)))
            else:
                st.phase = "CAPPED"
                st.allocated_max_depth_pages = self.min_host_pages
        return st
        # [AI_SLOT_END: RECORD_HOST_QUALITY_AND_SCALE_BUDGET]

    def can_fetch_more(self, url_or_host: str) -> bool:
        st = self._hosts.get(self._normalize_host(url_or_host))
        return True if st is None else (st.fetched_pages < st.allocated_max_depth_pages)

    def compute_corpus_icc1_and_reliability(self) -> Dict[str, float]:
        """Implements §4.2 of arXiv:2610.13321v1:
        Computes one-way ANOVA ICC1 and Spearman-Brown reliability across all sampled hosts.
        """
        score_map = {h: st.page_scores for h, st in self._hosts.items() if st.page_scores}
        icc1 = compute_shrout_fleiss_icc1(score_map)
        m_bar = (
            sum(len(v) for v in score_map.values()) / len(score_map)
            if score_map
            else 0.0
        )
        rel = spearman_brown_reliability(m_bar, icc1)
        return {
            "icc1": icc1,
            "mean_pages_per_host": round(m_bar, 3),
            "spearman_brown_reliability": rel,
        }

    def find_hidden_gem_hosts(self, quality_quantile: float = 0.75) -> List[HostBudgetState]:
        candidates = [st for st in self._hosts.values() if st.fetched_pages > 0]
        if not candidates:
            return []
        coverages = sorted(st.fetched_pages / max(1, st.known_urls or st.fetched_pages) for st in candidates)
        median_cov = coverages[len(coverages) // 2]
        densities = sorted(st.quality_density for st in candidates)
        q_idx = min(len(densities) - 1, max(0, int(math.floor(len(densities) * quality_quantile))))
        top_q = densities[q_idx]
        gems = [
            st
            for st in candidates
            if (st.fetched_pages / max(1, st.known_urls or st.fetched_pages)) <= median_cov
            and st.quality_density >= top_q
            and st.quality_density > 0.0
        ]
        gems.sort(key=lambda s: (-s.quality_density, s.fetched_pages))
        return gems

