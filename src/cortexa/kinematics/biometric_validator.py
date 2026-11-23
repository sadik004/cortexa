"""Two-Sample Kolmogorov-Smirnov & 1D Wasserstein Biometric Distribution Self-Auditor."""
from __future__ import annotations

import bisect
import math
import random
from typing import Any, Dict, List, Optional, Sequence


class BiometricDistributionValidator:
    """Audits synthetic mouse and keystroke telemetry against empirical human distributions."""

    def __init__(self, random_seed: int = 42) -> None:
        self.random_seed = int(random_seed)
        rng = random.Random(self.random_seed)
        self.baseline_samples: List[float] = [rng.gauss(103.0, 12.5) for _ in range(200)]

    def compute_wasserstein_1d(self, s1: Sequence[float], s2: Sequence[float]) -> float:
        """Computes 1D Earth Mover's Distance using uniform quantile alignment."""
        if not s1 or not s2:
            return 999.0
        a = sorted(float(x) for x in s1)
        b = sorted(float(x) for x in s2)
        n1, n2 = len(a), len(b)
        if n1 == n2:
            return round(sum(abs(x - y) for x, y in zip(a, b)) / float(n1), 6)
        den = float(n1 * n2)
        total_area = 0.0
        i = 0
        j = 0
        num_u = 0
        while i < n1 and j < n2:
            next_i = (i + 1) * n2
            next_j = (j + 1) * n1
            next_u = next_i if next_i < next_j else next_j
            total_area += abs(a[i] - b[j]) * (next_u - num_u)
            num_u = next_u
            if next_i == next_u:
                i += 1
            if next_j == next_u:
                j += 1
        return round(total_area / den, 6)

    def evaluate_distribution_alignment(
        self,
        samples: Optional[Sequence[float]] = None,
        *,
        synthetic_samples: Optional[Sequence[float]] = None,
        human_baseline: Optional[Sequence[float]] = None,
        alpha: float = 0.05,
    ) -> Dict[str, Any]:
        """Evaluates goodness-of-fit against human baseline via two-sample KS test and Wasserstein distance."""
        active_samples = samples if samples is not None else synthetic_samples
        if not active_samples or len(active_samples) < 3:
            return {
                "decision": "INSUFFICIENT_DATA",
                "p_value": 0.0,
                "ks_statistic": 1.0,
                "wasserstein_distance": 999.0,
                "is_human_indistinguishable": False,
            }

        s1 = sorted(float(x) for x in active_samples)
        if max(s1) - min(s1) < 1e-6:
            return {
                "decision": "ANOMALOUS",
                "p_value": 0.0,
                "ks_statistic": 1.0,
                "wasserstein_distance": 999.0,
                "is_human_indistinguishable": False,
            }

        s2 = sorted(float(x) for x in (human_baseline if human_baseline is not None else self.baseline_samples))
        n1, n2 = len(s1), len(s2)
        all_vals = sorted(set(s1 + s2))
        max_diff = 0.0

        for v in all_vals:
            cdf1 = bisect.bisect_right(s1, v) / n1
            cdf2 = bisect.bisect_right(s2, v) / n2
            diff = abs(cdf1 - cdf2)
            if diff > max_diff:
                max_diff = diff

        en = math.sqrt((n1 * n2) / (n1 + n2))
        lam = (en + 0.12 + 0.11 / en) * max_diff
        if lam <= 1e-8:
            p_val = 1.0
        elif lam < 1.0:
            x = (math.pi * math.pi) / (8.0 * lam * lam)
            cdf = (math.sqrt(2.0 * math.pi) / lam) * sum(
                math.exp(-((2 * k - 1) ** 2) * x) for k in range(1, 21)
            )
            p_val = max(0.0, min(1.0, 1.0 - cdf))
        else:
            series = sum(
                ((-1.0) ** (k - 1)) * math.exp(-2.0 * (k * k) * (lam * lam))
                for k in range(1, 21)
            )
            p_val = max(0.0, min(1.0, 2.0 * series))
        w_dist = self.compute_wasserstein_1d(s1, s2)
        passed = p_val >= float(alpha)

        return {
            "ks_statistic": round(max_diff, 4),
            "p_value": round(p_val, 4),
            "wasserstein_distance": w_dist,
            "is_human_indistinguishable": passed,
            "decision": "HUMAN_LIKE" if passed else "ANOMALOUS",
        }

