from __future__ import annotations





from dataclasses import dataclass, field

import math

from typing import Dict, List, Sequence

from urllib.parse import urlparse









@dataclass

class HostBudgetState:

    host: str

    probed_scores: List[float] = field(default_factory=list)

    allocated_budget: int = 3

    is_hidden_gem: bool = False









def compute_shrout_fleiss_icc1(host_samples: Dict[str, Sequence[float]]) -> float:

    """Computes Equation (2) of Ostendorff (arXiv:2610.13321v1): One-way random-effects ANOVA ICC(1)."""

    # [AI_SLOT_START: SHROUT_FLEISS_ONE_WAY_ANOVA_ICC1]

    groups = [list(vals) for vals in host_samples.values() if len(vals) >= 2]

    k = len(groups)

    if k < 2:

        return 0.0

    n_total = sum(len(g) for g in groups)

    if n_total <= k:

        return 0.0

    grand_mean = sum(sum(g) for g in groups) / float(n_total)

    msb = sum(len(g) * ((sum(g) / float(len(g)) - grand_mean) ** 2) for g in groups) / float(k - 1)

    msw = sum(sum((x - (sum(g) / float(len(g)))) ** 2 for x in g) for g in groups) / float(n_total - k)

    n_0 = (n_total - (sum(len(g) ** 2 for g in groups) / float(n_total))) / float(k - 1)

    if n_0 <= 1e-9:

        return 0.0

    sigma_between = max(0.0, (msb - msw) / n_0)

    sigma_within = max(0.0, msw)

    denom = sigma_between + sigma_within

    return round(sigma_between / denom, 6) if denom > 1e-12 else 0.0

    # [AI_SLOT_END: SHROUT_FLEISS_ONE_WAY_ANOVA_ICC1]









def spearman_brown_reliability(icc1: float, mean_sample_size: float) -> float:

    """Computes Equation (3) of Ostendorff (arXiv:2610.13321v1): R(m) = (m * ICC1) / (1 + (m - 1) * ICC1)."""

    # [AI_SLOT_START: SPEARMAN_BROWN_HOST_RELIABILITY]

    if icc1 > 1.0 and mean_sample_size <= 1.0:

        icc1, mean_sample_size = mean_sample_size, icc1

    if icc1 <= 0.0 or mean_sample_size <= 0.0:

        return 0.0

    denom = 1.0 + (mean_sample_size - 1.0) * icc1

    return round(max(0.0, min(1.0, (mean_sample_size * icc1) / denom)), 6) if denom > 1e-9 else 0.0

    # [AI_SLOT_END: SPEARMAN_BROWN_HOST_RELIABILITY]









class SampleThenDeepenAllocator:

    """Implements Section 4.3 & 4.4 of arXiv:2610.13321v1: k=3 probe sampling, quality density, and hidden-gem deepening."""





    def __init__(self, probe_k: int = 3, max_host_budget: int = 100, quality_threshold: float = 0.65) -> None:

        self.probe_k = max(1, int(probe_k))

        self.max_host_budget = max(5, int(max_host_budget))

        self.quality_threshold = quality_threshold

        self.hosts: Dict[str, HostBudgetState] = {}





    def record_page_quality(self, url_or_host: str, quality_score: float) -> HostBudgetState:

        # [AI_SLOT_START: SAMPLE_THEN_DEEPEN_BUDGET_ALLOCATION]

        host = (urlparse(url_or_host).netloc or url_or_host).lower().strip()

        state = self.hosts.get(host)

        if state is None:

            state = HostBudgetState(host=host, allocated_budget=self.probe_k)

            self.hosts[host] = state

        state.probed_scores.append(max(0.0, min(1.0, float(quality_score))))





        if len(state.probed_scores) >= self.probe_k:

            high_q = sum(1 for s in state.probed_scores if s >= self.quality_threshold)

            density = (high_q + 1.0) / float(len(state.probed_scores) + 2.0)

            state.allocated_budget = max(self.probe_k, int(round(self.max_host_budget * density)))

            state.is_hidden_gem = (len(state.probed_scores) <= self.probe_k + 2) and (density >= 0.70)

        return state

        # [AI_SLOT_END: SAMPLE_THEN_DEEPEN_BUDGET_ALLOCATION]

Veil_compute_shrout_fleiss_icc1 = compute_shrout_fleiss_icc1
