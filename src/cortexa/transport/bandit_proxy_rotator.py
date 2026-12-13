"""Thread-Safe Non-Stationary Multi-Armed Bandit (Discounted Thompson Sampling + UCB1) Proxy Router."""
from __future__ import annotations

from dataclasses import dataclass
import math
import random
import re
import threading
import time
from typing import Any, Dict, List, Optional, Sequence

_PROXY_CRED_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.\-]*://)([^/@\s:]+):([^/@\s]+)@")


def _redact_proxy_url(url: str) -> str:
    return _PROXY_CRED_RE.sub(r"\1[REDACTED]@", str(url or ""))


def _require_finite_positive(val: float, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval):
        raise ValueError(f"{name} must be finite, got {val!r}")
    if allow_zero and fval < 0.0:
        raise ValueError(f"{name} must be >= 0, got {val!r}")
    if not allow_zero and fval <= 0.0:
        raise ValueError(f"{name} must be > 0, got {val!r}")
    return fval


@dataclass
class ProxyArmState:
    proxy_url: str
    alpha: float = 1.0
    beta: float = 1.0
    pulls: int = 0
    successes: int = 0
    failures: int = 0
    consecutive_failures: int = 0
    ewma_rtt_ms: float = 200.0
    cooldown_until: float = 0.0

    def __repr__(self) -> str:
        safe_url = _redact_proxy_url(self.proxy_url)
        return (
            f"ProxyArmState(proxy_url={safe_url!r}, alpha={self.alpha}, beta={self.beta}, "
            f"pulls={self.pulls}, successes={self.successes}, failures={self.failures}, "
            f"ewma_rtt_ms={self.ewma_rtt_ms}, cooldown_until={self.cooldown_until})"
        )

    @property
    def ema_latency_ms(self) -> float:
        return self.ewma_rtt_ms

    @ema_latency_ms.setter
    def ema_latency_ms(self, val: float) -> None:
        self.ewma_rtt_ms = float(val)

    @property
    def empirical_mean(self) -> float:
        denom = self.alpha + self.beta
        if not (math.isfinite(self.alpha) and math.isfinite(self.beta) and math.isfinite(denom)) or denom <= 0.0:
            return 0.5
        return self.alpha / denom

    def is_available(self, now: Optional[float] = None) -> bool:
        cur = time.time() if now is None else float(now)
        return cur >= self.cooldown_until


class BanditProxyRotator:
    """Thread-safe non-stationary proxy router via UCB1 or Discounted Thompson Sampling."""

    _CHALLENGE_CODES = frozenset({403, 407, 429, 502, 503, 504})

    def __init__(
        self,
        proxies: Optional[Sequence[str]] = None,
        exploration_c: float = 0.7,
        rtt_penalty_weight: float = 0.15,
        base_cooldown_sec: float = 15.0,
        max_cooldown_sec: float = 600.0,
        seed: Optional[int] = 42,
        tau_latency_ms: float = 1500.0,
        decay_gamma: float = 0.98,
    ) -> None:
        if proxies is not None and len(proxies) == 0:
            raise ValueError("BanditProxyRotator requires at least one proxy URL")
        _require_finite_positive(decay_gamma, "decay_gamma")
        if not (0.0 < float(decay_gamma) <= 1.0):
            raise ValueError(f"decay_gamma must be in (0.0, 1.0], got {decay_gamma}")
        _require_finite_positive(tau_latency_ms, "tau_latency_ms")
        _require_finite_positive(base_cooldown_sec, "base_cooldown_sec", allow_zero=True)
        _require_finite_positive(exploration_c, "exploration_c", allow_zero=True)
        _require_finite_positive(rtt_penalty_weight, "rtt_penalty_weight", allow_zero=True)
        _require_finite_positive(max_cooldown_sec, "max_cooldown_sec", allow_zero=True)
        resolved = list(proxies) if proxies is not None else ["direct://local"]
        self.exploration_c = float(exploration_c)
        self.rtt_penalty_weight = float(rtt_penalty_weight)
        self.base_cooldown_sec = float(base_cooldown_sec)
        self.max_cooldown_sec = float(max_cooldown_sec)
        self.tau_latency_ms = float(tau_latency_ms)
        self.decay_gamma = float(decay_gamma)
        self._rng = random.Random(seed)
        self._lock = threading.RLock()
        self._arms: Dict[str, ProxyArmState] = {p: ProxyArmState(proxy_url=p) for p in resolved}
        self._total_pulls = 0
        self._round_robin_idx = 0

    def _get_or_create_arm(self, proxy_url: str) -> ProxyArmState:
        with self._lock:
            if proxy_url not in self._arms:
                self._arms[proxy_url] = ProxyArmState(proxy_url=proxy_url)
            return self._arms[proxy_url]

    def compute_ucb1_score(self, arm: ProxyArmState) -> float:
        """Computes Upper Confidence Bound score with +inf cold-start guarantee and latency penalty."""
        with self._lock:
            if arm.pulls <= 0:
                return float("inf")
            n_i = arm.pulls
            total_n = max(1, self._total_pulls)
            exploit = arm.empirical_mean
            explore = self.exploration_c * math.sqrt((2.0 * math.log(total_n + 1.0)) / n_i)
            rtt_penalty = self.rtt_penalty_weight * (arm.ewma_rtt_ms / 1000.0)
            return round(exploit + explore - rtt_penalty, 6)

    def sample_thompson_score(self, arm: ProxyArmState) -> float:
        """Samples theta_i ~ Beta(alpha_i, beta_i) scaled by exp(-ewma_rtt_ms / tau_latency_ms)."""
        with self._lock:
            theta = self._rng.betavariate(max(1e-5, arm.alpha), max(1e-5, arm.beta))
            latency_factor = math.exp(-max(1.0, arm.ewma_rtt_ms) / self.tau_latency_ms)
            return round(theta * latency_factor, 6)

    def select_proxy(self, policy: str = "ucb1", now: Optional[float] = None) -> ProxyArmState:
        """Thread-safely selects the best non-quarantined proxy arm under policy."""
        cur = time.time() if now is None else float(now)
        with self._lock:
            available = [arm for arm in self._arms.values() if arm.is_available(cur)]
            if not available:
                available = [min(self._arms.values(), key=lambda a: a.cooldown_until)]
            pol = policy.lower()
            if pol == "round_robin":
                arm = available[self._round_robin_idx % len(available)]
                self._round_robin_idx += 1
                return arm
            if pol == "thompson":
                return max(available, key=self.sample_thompson_score)
            return max(available, key=self.compute_ucb1_score)

    def record_feedback(
        self,
        proxy_url: str,
        success: bool,
        latency_ms: float = 200.0,
        is_challenge: bool = False,
        now: Optional[float] = None,
    ) -> ProxyArmState:
        """Thread-safely updates discounted Beta(alpha, beta), EWMA RTT, and bounded cooldown."""
        if now is None:
            cur = time.time()
        else:
            cur = float(now)
            if not math.isfinite(cur):
                raise ValueError(f"now must be finite, got {now!r}")
        lat = _require_finite_positive(latency_ms, "latency_ms", allow_zero=True)
        with self._lock:
            arm = self._arms.setdefault(proxy_url, ProxyArmState(proxy_url=proxy_url))
            self._total_pulls += 1
            arm.pulls += 1
            arm.ewma_rtt_ms = round((0.7 * arm.ewma_rtt_ms) + (0.3 * max(1.0, lat)), 2)

            if success and not is_challenge:
                arm.successes += 1
                arm.alpha = max(1.0, self.decay_gamma * arm.alpha) + 1.0
                arm.beta = max(1.0, self.decay_gamma * arm.beta)
                arm.consecutive_failures = 0
                arm.cooldown_until = 0.0
            else:
                penalty = 3.0 if is_challenge else 1.5
                arm.failures += 1
                arm.alpha = max(1.0, self.decay_gamma * arm.alpha)
                arm.beta = max(1.0, self.decay_gamma * arm.beta) + penalty
                arm.consecutive_failures += 1
                exp_power = min(30, max(0, arm.consecutive_failures - 1))
                cooldown = min(
                    self.max_cooldown_sec,
                    self.base_cooldown_sec * (2 ** exp_power),
                )
                arm.cooldown_until = cur + cooldown
            return arm

    def record_outcome(
        self,
        proxy_url: str,
        status_code: int,
        rtt_ms: float,
        now: Optional[float] = None,
    ) -> ProxyArmState:
        """Updates Beta(alpha, beta), EWMA RTT, and exponential cooldown state based on HTTP status."""
        code = int(status_code)
        is_challenge = code in self._CHALLENGE_CODES
        is_success = (200 <= code < 400) and not is_challenge
        return self.record_feedback(
            proxy_url=proxy_url,
            success=is_success,
            latency_ms=rtt_ms,
            is_challenge=is_challenge,
            now=now,
        )

    def add_proxy(self, host: str, port: int, protocol: str = "http", **kwargs: object) -> ProxyArmState:
        _ = kwargs
        return self.add_proxy_url(f"{protocol}://{host}:{port}")

    def add_proxy_url(self, url: str) -> ProxyArmState:
        return self._get_or_create_arm(url)

    def get_proxy(
        self, session_id: Optional[str] = None, policy: str = "ucb1", **kwargs: object
    ) -> ProxyArmState:
        _ = (session_id, kwargs)
        return self.select_proxy(policy=policy)

    def report_success(self, node: object, latency_ms: float = 50.0) -> ProxyArmState:
        key = getattr(node, "proxy_url", None) or str(node)
        return self.record_feedback(key, success=True, latency_ms=latency_ms, is_challenge=False)

    def report_failure(
        self,
        node: object,
        quarantine_seconds: Optional[float] = None,
        is_challenge: bool = False,
        latency_ms: float = 1000.0,
        status_code: Optional[int] = None,
        is_waf_challenge: bool = False,
    ) -> ProxyArmState:
        key = getattr(node, "proxy_url", None) or str(node)
        is_chal = is_challenge or is_waf_challenge or (
            int(status_code) in self._CHALLENGE_CODES if status_code is not None else False
        )
        if quarantine_seconds is not None:
            q_sec = _require_finite_positive(quarantine_seconds, "quarantine_seconds", allow_zero=True)
        else:
            q_sec = None
        with self._lock:
            arm = self.record_feedback(key, success=False, latency_ms=latency_ms, is_challenge=is_chal)
            if q_sec is not None:
                arm.cooldown_until = time.time() + q_sec
            return arm

    def export_state(self) -> Dict[str, Dict[str, Any]]:
        """Thread-safely serializes all arm posteriors and cooldowns for cross-worker sync."""
        with self._lock:
            return {
                url: {
                    "alpha": float(arm.alpha),
                    "beta": float(arm.beta),
                    "ewma_rtt_ms": float(arm.ewma_rtt_ms),
                    "pulls": int(arm.pulls),
                    "successes": int(arm.successes),
                    "failures": int(arm.failures),
                    "consecutive_failures": int(arm.consecutive_failures),
                    "cooldown_until": float(arm.cooldown_until),
                }
                for url, arm in self._arms.items()
            }

    def import_state(self, state_map: Dict[str, Dict[str, Any]], blend_weight: float = 0.5) -> None:
        """Thread-safely merges remote arm posteriors via convex combination under self._lock."""
        bw = float(blend_weight)
        if not math.isfinite(bw):
            raise ValueError(f"blend_weight must be finite, got {blend_weight!r}")
        w = max(0.0, min(1.0, bw))
        with self._lock:
            for proxy_url, remote in state_map.items():
                r_alpha = _require_finite_positive(remote.get("alpha", 1.0), "alpha")
                r_beta = _require_finite_positive(remote.get("beta", 1.0), "beta")
                r_rtt = _require_finite_positive(remote.get("ewma_rtt_ms", 200.0), "ewma_rtt_ms", allow_zero=True)
                r_cd = _require_finite_positive(remote.get("cooldown_until", 0.0), "cooldown_until", allow_zero=True)
                arm = self._get_or_create_arm(proxy_url)
                arm.alpha = max(1.0, (1.0 - w) * arm.alpha + w * r_alpha)
                arm.beta = max(1.0, (1.0 - w) * arm.beta + w * r_beta)
                arm.ewma_rtt_ms = round((1.0 - w) * arm.ewma_rtt_ms + w * r_rtt, 2)
                arm.successes = max(arm.successes, int(remote.get("successes", 0)))
                arm.failures = max(arm.failures, int(remote.get("failures", 0)))
                arm.pulls = max(arm.pulls, int(remote.get("pulls", 0)), arm.successes + arm.failures)
                arm.consecutive_failures = max(
                    arm.consecutive_failures, int(remote.get("consecutive_failures", 0))
                )
                arm.cooldown_until = max(arm.cooldown_until, r_cd)
            self._total_pulls = max(self._total_pulls, sum(a.pulls for a in self._arms.values()))
