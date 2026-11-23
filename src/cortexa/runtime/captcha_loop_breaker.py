from __future__ import annotations





import math

from dataclasses import dataclass

from typing import List, Optional

from pydantic import BaseModel, Field





@dataclass

class LoopReport:

    is_loop_detected: bool

    cycle_length: int

    poisson_p_value: float

    current_trust_score: float

    should_rotate_proxy: bool

    reason: Optional[str] = None





class CAPTCHAInfiniteLoopBreaker:

    """Detects redirect/CAPTCHA cycles of period k in {1, 2, 3} and computes Poisson tail + Bayesian trust decay."""





    def __init__(self, lambda_hops: float = 1.2, trust_decay_gamma: float = 0.65, min_trust: float = 0.20) -> None:

        self.lambda_hops = lambda_hops

        self.trust_decay_gamma = trust_decay_gamma

        self.min_trust = min_trust

        self.history: List[str] = []

        self._url_counts: dict[str, int] = {}

        self._challenge_hops: int = 0





    def record_hop(self, normalized_url: str) -> LoopReport:

        # [AI_SLOT_START: MARKOV_POISSON_CAPTCHA_LOOP_BREAKER]

        self.history.append(normalized_url)

        self._url_counts[normalized_url] = self._url_counts.get(normalized_url, 0) + 1

        n = len(self.history)





        detected_cycle = 0

        for k in range(1, min(13, (n // 2) + 1)):

            if self.history[-k:] == self.history[-2 * k : -k]:

                detected_cycle = k

                break





        challenge_markers = ("cf", "captcha", "challenge", "turnstile", "datadome", "interstitial")

        url_low = normalized_url.lower()

        is_challenge_url = any(m in url_low for m in challenge_markers)

        if is_challenge_url:

            self._challenge_hops += 1

        is_challenge = is_challenge_url or detected_cycle > 0

        repeated_count = max(self._url_counts[normalized_url], self._challenge_hops)





        # Poisson survival tail P(X >= k_obs) = 1 - sum_{i=0}^{k_obs-1} (e^-lambda * lambda^i / i!)

        k_obs = repeated_count if is_challenge else 1

        cdf_below = 0.0

        log_lam = math.log(max(1e-12, self.lambda_hops)) if self.lambda_hops > 0.0 else float("-inf")

        for i in range(max(0, k_obs)):

            if self.lambda_hops <= 0.0:

                if i == 0:

                    cdf_below += 1.0

                continue

            log_p = -self.lambda_hops + (i * log_lam) - math.lgamma(i + 1)

            if log_p > -745.0:

                cdf_below += math.exp(log_p)

        poisson_p = max(0.0, min(1.0, 1.0 - cdf_below))





        effective_steps = repeated_count if is_challenge else max(0, repeated_count - 1)

        trust = math.exp(-self.trust_decay_gamma * float(effective_steps))





        is_loop = detected_cycle > 0

        should_rotate = is_loop or (trust < self.min_trust)

        reason: Optional[str] = None

        if is_loop:

            reason = f"CYCLE_LENGTH_{detected_cycle}"

        elif trust < self.min_trust:

            reason = "TRUST_BELOW_THRESHOLD"





        return LoopReport(

            is_loop_detected=is_loop,

            cycle_length=detected_cycle,

            poisson_p_value=poisson_p,

            current_trust_score=trust,

            should_rotate_proxy=should_rotate,

            reason=reason,

        )

        # [AI_SLOT_END: MARKOV_POISSON_CAPTCHA_LOOP_BREAKER]

class StatefulEvasionTracker:

    """Tracks rolling request rate, delay jitter variance, memory pressure, and composite sessional threat index [0..100]."""





    def __init__(self) -> None:

        self.request_count = 0

        self.captcha_count = 0

        self.memory_samples_mb: List[float] = []





    def record_request(self, is_captcha: bool = False, memory_mb: float = 350.0) -> None:

        self.request_count += 1

        if is_captcha:

            self.captcha_count += 1

        self.memory_samples_mb.append(float(memory_mb))





    def compute_adaptive_threat_index(self) -> float:

        if self.request_count == 0:

            return 0.0

        captcha_ratio = self.captcha_count / float(self.request_count)

        avg_mem = sum(self.memory_samples_mb) / float(len(self.memory_samples_mb)) if self.memory_samples_mb else 300.0

        mem_penalty = max(0.0, (avg_mem - 450.0) / 20.0)

        return min(100.0, round((captcha_ratio * 75.0) + mem_penalty, 2))
