from __future__ import annotations





from dataclasses import dataclass

import math

from typing import List

from pydantic import BaseModel, Field





class TrackerConfig(BaseModel):

    rolling_window_sec: float = Field(default=60.0, ge=5.0, le=3600.0)

    min_jitter_sigma_ms: float = Field(default=25.0, ge=1.0, le=500.0)

    max_rpm_threshold: float = Field(default=90.0, ge=5.0, le=600.0)





@dataclass

class SessionTelemetrySnapshot:

    total_requests: int

    rolling_rpm: float

    interval_jitter_sigma_ms: float

    interval_jitter_variance: float

    active_proxy_id: str

    proxy_rotation_count: int

    ip_reputation: float

    adaptive_threat_index: float





class StatefulEvasionTracker:

    """Tracks rolling session RPM, inter-request interval jitter sigma, active proxy rotations, and IP reputation."""





    def __init__(self, config: TrackerConfig | None = None, initial_proxy: str = "proxy-primary-01") -> None:

        self.config = config or TrackerConfig()

        self.active_proxy_id = initial_proxy

        self.proxy_history: List[str] = [initial_proxy]

        self.proxy_rotation_count = 0

        self.timestamps_sec: List[float] = []

        self.memory_samples_mb: List[float] = []

        self.captcha_encounters = 0

        self.ip_reputation = 1.0





    def record_request(self, timestamp_sec: float) -> None:

        # [AI_SLOT_START: RECORD_SESSION_REQUEST_AND_DECAY]

        self.timestamps_sec.append(float(timestamp_sec))

        cutoff = float(timestamp_sec) - self.config.rolling_window_sec

        while self.timestamps_sec and self.timestamps_sec[0] < cutoff:

            self.timestamps_sec.pop(0)

        self.ip_reputation = max(0.05, min(1.0, self.ip_reputation - 0.002))

        # [AI_SLOT_END: RECORD_SESSION_REQUEST_AND_DECAY]





    def rotate_proxy(self, new_proxy_id: str) -> str:

        # [AI_SLOT_START: TRACK_ACTIVE_PROXY_ROTATION]

        if new_proxy_id and new_proxy_id != self.active_proxy_id:

            self.active_proxy_id = new_proxy_id

            self.proxy_history.append(new_proxy_id)

            self.proxy_rotation_count += 1

            self.ip_reputation = min(1.0, round(self.ip_reputation + 0.25, 4))

        return self.active_proxy_id

        # [AI_SLOT_END: TRACK_ACTIVE_PROXY_ROTATION]





    def register_captcha(self) -> None:

        self.captcha_encounters += 1

        self.ip_reputation = max(0.05, round(self.ip_reputation * 0.78, 4))





    def compute_interval_jitter_stats(self) -> tuple[float, float]:

        # [AI_SLOT_START: COMPUTE_INTERVAL_JITTER_SIGMA]

        if len(self.timestamps_sec) < 3:

            return (0.0, 0.0)

        intervals_ms = [

            (self.timestamps_sec[i] - self.timestamps_sec[i - 1]) * 1000.0

            for i in range(1, len(self.timestamps_sec))

        ]

        mean_iv = sum(intervals_ms) / float(len(intervals_ms))

        denom_iv = float(len(intervals_ms) - 1) if len(intervals_ms) >= 2 else 1.0

        variance = sum((iv - mean_iv) ** 2 for iv in intervals_ms) / denom_iv

        sigma = math.sqrt(max(0.0, variance))

        return (sigma, variance)

        # [AI_SLOT_END: COMPUTE_INTERVAL_JITTER_SIGMA]





    def snapshot(self) -> SessionTelemetrySnapshot:

        # [AI_SLOT_START: BUILD_SESSION_TELEMETRY_SNAPSHOT]

        n = len(self.timestamps_sec)

        if n <= 1:

            rpm = float(n)

        else:

            span_sec = max(1e-3, self.timestamps_sec[-1] - self.timestamps_sec[0])

            rpm = ((n - 1) / span_sec) * 60.0





        sigma_ms, variance = self.compute_interval_jitter_stats()

        low_jitter_penalty = 0.25 if (n >= 4 and sigma_ms < self.config.min_jitter_sigma_ms) else 0.0

        high_rpm_penalty = 0.25 if rpm > self.config.max_rpm_threshold else 0.0

        threat = min(1.0, max(0.0, (1.0 - self.ip_reputation) + low_jitter_penalty + high_rpm_penalty))





        return SessionTelemetrySnapshot(

            total_requests=n,

            rolling_rpm=round(rpm, 3),

            interval_jitter_sigma_ms=round(sigma_ms, 3),

            interval_jitter_variance=round(variance, 3),

            active_proxy_id=self.active_proxy_id,

            proxy_rotation_count=self.proxy_rotation_count,

            ip_reputation=round(self.ip_reputation, 4),

            adaptive_threat_index=round(threat, 4),

        )

        # [AI_SLOT_END: BUILD_SESSION_TELEMETRY_SNAPSHOT]
