from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Tuple
from pydantic import BaseModel, Field


@dataclass
class ValidationReport:
    is_valid: bool
    ks_statistic: float
    wasserstein_distance: float
    sample_count: int
    rejection_reason: str | None = None
    scale_invariant_wasserstein: float | None = None


class BiometricDistributionValidator:
    """Validates synthetic kinematic telemetry against empirical human distributions via Two-Sample KS and 1D Wasserstein."""

    def __init__(self, ks_threshold: float = 0.20, wasserstein_threshold: float = 15.0) -> None:
        self.ks_threshold = ks_threshold
        self.wasserstein_threshold = wasserstein_threshold

    def compute_two_sample_ks(self, sample1: List[float], sample2: List[float]) -> float:
        # [AI_SLOT_START: COMPUTE_TWO_SAMPLE_KS]
        if not sample1 or not sample2:
            return 1.0
        s1 = sorted(float(x) for x in sample1)
        s2 = sorted(float(x) for x in sample2)
        n1 = len(s1)
        n2 = len(s2)

        i = 0
        j = 0
        max_diff = 0.0
        while i < n1 and j < n2:
            v1 = s1[i]
            v2 = s2[j]
            if v1 <= v2:
                while i < n1 and s1[i] == v1:
                    i += 1
            if v2 <= v1:
                while j < n2 and s2[j] == v2:
                    j += 1
            cdf1 = i / n1
            cdf2 = j / n2
            diff = abs(cdf1 - cdf2)
            if diff > max_diff:
                max_diff = diff
        return max(0.0, min(1.0, max_diff))
        # [AI_SLOT_END: COMPUTE_TWO_SAMPLE_KS]

    def compute_wasserstein_1d(self, sample1: List[float], sample2: List[float]) -> float:
        # [AI_SLOT_START: COMPUTE_WASSERSTEIN_1D]
        if not sample1 or not sample2:
            return float("inf")
        s1 = sorted(float(x) for x in sample1)
        s2 = sorted(float(x) for x in sample2)
        n1 = len(s1)
        n2 = len(s2)
        if n1 == n2:
            return sum(abs(a - b) for a, b in zip(s1, s2)) / float(n1)
        den = float(n1 * n2)
        total_area = 0.0
        i = 0
        j = 0
        num_u = 0
        while i < n1 and j < n2:
            next_i = (i + 1) * n2
            next_j = (j + 1) * n1
            next_u = next_i if next_i < next_j else next_j
            total_area += abs(s1[i] - s2[j]) * (next_u - num_u)
            num_u = next_u
            if next_i == next_u:
                i += 1
            if next_j == next_u:
                j += 1
        return total_area / den
        # [AI_SLOT_END: COMPUTE_WASSERSTEIN_1D]

    def compute_pooled_scale(self, sample1: List[float], sample2: List[float]) -> float:
        if not sample1 or not sample2:
            return 1.0
        n1 = len(sample1)
        n2 = len(sample2)
        m1 = sum(sample1) / float(n1)
        m2 = sum(sample2) / float(n2)
        ss1 = sum((x - m1) ** 2 for x in sample1)
        ss2 = sum((x - m2) ** 2 for x in sample2)
        deg_freedom = n1 + n2 - 2
        if deg_freedom > 0:
            pooled_var = (ss1 + ss2) / float(deg_freedom)
            std_p = math.sqrt(pooled_var) if pooled_var > 0.0 else 0.0
        else:
            std_p = 0.0

        if std_p > 1.0:
            return std_p

        all_vals = [float(x) for x in sample1] + [float(x) for x in sample2]
        span = max(all_vals) - min(all_vals)
        if span > 1.0:
            return span
        return 1.0

    def compute_scale_invariant_wasserstein_1d(self, sample1: List[float], sample2: List[float]) -> float:
        w1 = self.compute_wasserstein_1d(sample1, sample2)
        if not math.isfinite(w1):
            return w1
        scale = self.compute_pooled_scale(sample1, sample2)
        return w1 / scale

    def validate(
        self,
        synthetic_samples: List[float],
        reference_samples: List[float],
        scale_invariant: bool = True,
    ) -> ValidationReport:
        # [AI_SLOT_START: VALIDATE_BIOMETRIC_DISTRIBUTION]
        if not synthetic_samples or not reference_samples:
            return ValidationReport(
                is_valid=False,
                ks_statistic=1.0,
                wasserstein_distance=float("inf"),
                sample_count=len(synthetic_samples),
                rejection_reason="EMPTY_SAMPLE_SET",
                scale_invariant_wasserstein=float("inf"),
            )
        ks = self.compute_two_sample_ks(synthetic_samples, reference_samples)
        w1 = self.compute_wasserstein_1d(synthetic_samples, reference_samples)
        w_eval = self.compute_scale_invariant_wasserstein_1d(synthetic_samples, reference_samples) if scale_invariant else w1

        reasons: List[str] = []
        if ks > self.ks_threshold:
            reasons.append(f"KS_EXCEEDED({ks:.4f}>{self.ks_threshold:.4f})")
        if w_eval > self.wasserstein_threshold:
            reasons.append(f"WASSERSTEIN_EXCEEDED({w_eval:.4f}>{self.wasserstein_threshold:.4f})")

        is_ok = len(reasons) == 0
        return ValidationReport(
            is_valid=is_ok,
            ks_statistic=ks,
            wasserstein_distance=w1,
            sample_count=len(synthetic_samples),
            rejection_reason="; ".join(reasons) if reasons else None,
            scale_invariant_wasserstein=w_eval,
        )
        # [AI_SLOT_END: VALIDATE_BIOMETRIC_DISTRIBUTION]
