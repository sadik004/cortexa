from __future__ import annotations





import math

import random

from typing import List

from pydantic import BaseModel, Field





class GazeConfig(BaseModel):

    mean_fixation_ms: float = Field(default=220.0, ge=100.0, le=500.0)

    damping_factor: float = Field(default=0.85, ge=0.5, le=0.99)

    sensor_jitter_enabled: bool = True





class GazeFixation(BaseModel):

    x: float

    y: float

    duration_ms: float





class NewtonianGazeEngine:

    """Simulates foveal fixation dwell pauses and optical mouse sensor quantization jitter."""





    def __init__(self, config: GazeConfig | None = None, seed: int = 11901) -> None:

        self.config = config or GazeConfig()

        self._rng = random.Random(seed)

        self._jitter_choices = (-0.5, 0.0, 0.5)





    def sample_foveal_pause(self) -> float:

        # [AI_SLOT_START: SAMPLE_FOVEAL_PAUSE]

        # Bounded low-variance Erlang/Exponential blend centered on mean_fixation_ms within [80.0, 800.0]

        theta = max(1.0, (self.config.mean_fixation_ms - 80.0) / 2.0)

        for _ in range(32):

            u1 = max(1e-6, min(1.0 - 1e-6, self._rng.random()))

            u2 = max(1e-6, min(1.0 - 1e-6, self._rng.random()))

            sample = 80.0 + (-math.log(u1) - math.log(u2)) * theta

            if 80.0 <= sample <= 800.0:

                return sample

        return min(800.0, 80.0 + min(720.0, 2.0 * theta))

        # [AI_SLOT_END: SAMPLE_FOVEAL_PAUSE]





    def apply_sensor_quantization(self, x: float, y: float) -> tuple[float, float]:

        # [AI_SLOT_START: APPLY_SENSOR_QUANTIZATION]

        if not self.config.sensor_jitter_enabled:

            return (x, y)

        jx = self._rng.choice(self._jitter_choices)

        jy = self._rng.choice(self._jitter_choices)

        return (x + jx, y + jy)

        # [AI_SLOT_END: APPLY_SENSOR_QUANTIZATION]

class CognitiveGazePhysics:

    """Inertial wheel/touchpad scroll physics with elastic overscroll bounce and 230-WPM reading pauses."""





    def __init__(self, seed: int = 42) -> None:

        self._rng = random.Random(seed)





    def calculate_reading_delay(self, word_count: int, reading_wpm: float = 230.0) -> float:

        if word_count <= 0:

            return self._rng.uniform(0.4, 0.8)

        base_sec = (word_count / max(50.0, reading_wpm)) * 60.0

        variance = self._rng.gauss(0.0, 0.15 * base_sec)

        return min(8.0, max(0.6, base_sec + variance))





    def generate_inertial_scroll_trajectory(

        self,

        total_delta_y: int,

        steps: int = 15,

        overshoot_ratio: float = 0.08,

    ) -> List[int]:

        if total_delta_y == 0:

            return []

        direction = 1 if total_delta_y > 0 else -1

        abs_delta = abs(total_delta_y)

        target_over = abs_delta * (1.0 + max(0.0, overshoot_ratio))

        n = max(4, int(steps))

        increments: List[int] = []

        acc = 0.0

        for i in range(n):

            t = (i + 1) / float(n)

            ease = 1.0 - math.pow(1.0 - t, 2.6)

            step_val = max(1, int(round((target_over * ease) - acc)))

            acc += step_val

            increments.append(direction * step_val)

        rebound = int(round(acc - abs_delta))

        if rebound > 0:

            b1 = rebound // 2

            b2 = rebound - b1

            if b1 > 0:

                increments.append(-direction * b1)

            if b2 > 0:

                increments.append(-direction * b2)

        return increments
