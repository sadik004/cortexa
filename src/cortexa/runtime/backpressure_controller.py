from __future__ import annotations

import time





import math

from dataclasses import dataclass

from typing import Tuple

from pydantic import BaseModel, Field





class WatermarkConfig(BaseModel):

    min_concurrency: int = Field(default=2, ge=1)

    max_concurrency: int = Field(default=32, ge=2)

    ram_high_watermark_pct: float = Field(default=85.0, ge=50.0, le=95.0)

    ram_low_watermark_pct: float = Field(default=65.0, ge=30.0, le=80.0)





@dataclass

class ConcurrencyGrant:

    granted: bool

    current_concurrency: int

    max_concurrency: int

    backpressure_active: bool





class DynamicBackpressureController:

    """TCP-Vegas / AIMD inspired concurrency watermark controller."""





    def __init__(self, config: WatermarkConfig | None = None, cooldown_sec: float = 0.5) -> None:

        self.config = config or WatermarkConfig()

        self.current_window = self.config.min_concurrency

        self.active_workers = 0

        self.cooldown_sec = max(0.0, float(cooldown_sec))

        self._last_scale_dir = ""

        self._last_scale_ts = 0.0





    def inspect_capacity(self, current_ram_pct: float) -> ConcurrencyGrant:

        backpressure_active = current_ram_pct >= self.config.ram_high_watermark_pct

        return ConcurrencyGrant(

            granted=(not backpressure_active) and (self.active_workers < self.current_window),

            current_concurrency=self.active_workers,

            max_concurrency=self.current_window,

            backpressure_active=backpressure_active,

        )

    def evaluate_capacity(self, current_ram_pct: float) -> ConcurrencyGrant:

        # [AI_SLOT_START: AIMD_EVALUATE_CAPACITY]

        backpressure_active = current_ram_pct >= self.config.ram_high_watermark_pct

        now = time.monotonic()

        if backpressure_active:

            if self._last_scale_dir != "DOWN" or (now - self._last_scale_ts) >= self.cooldown_sec:

                self.current_window = max(self.config.min_concurrency, self.current_window // 2)

                self._last_scale_dir = "DOWN"

                self._last_scale_ts = now

        elif current_ram_pct < self.config.ram_low_watermark_pct:

            self.current_window = min(self.config.max_concurrency, self.current_window + 1)

            self._last_scale_dir = "UP"

            self._last_scale_ts = now





        granted = (not backpressure_active) and (self.active_workers < self.current_window)

        if granted:

            self.active_workers += 1





        return ConcurrencyGrant(

            granted=granted,

            current_concurrency=self.active_workers,

            max_concurrency=self.current_window,

            backpressure_active=backpressure_active,

        )

        # [AI_SLOT_END: AIMD_EVALUATE_CAPACITY]





    def release_slot(self) -> None:

        # [AI_SLOT_START: RELEASE_CONCURRENCY_SLOT]

        self.active_workers = max(0, self.active_workers - 1)

        # [AI_SLOT_END: RELEASE_CONCURRENCY_SLOT]
