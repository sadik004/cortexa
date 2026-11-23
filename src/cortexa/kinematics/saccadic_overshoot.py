from __future__ import annotations





import math

import random

from dataclasses import dataclass

from typing import List, Tuple

from pydantic import BaseModel, Field





class OvershootConfig(BaseModel):

    overshoot_ratio_min: float = Field(default=0.03, ge=0.01, le=0.05)

    overshoot_ratio_max: float = Field(default=0.07, ge=0.01, le=0.15)

    slip_sigma_px: float = Field(default=0.85, ge=0.1, le=2.0)

    correction_duration_ms: float = Field(default=55.0, ge=30.0, le=100.0)





@dataclass

class Point2D:

    x: float

    y: float





class SaccadicOvershootCompensator:

    """Models ballistic primary submovement overshoot and mechanical button-down click slip."""





    def __init__(self, config: OvershootConfig | None = None, seed: int = 11701) -> None:

        self.config = config or OvershootConfig()

        self._rng = random.Random(seed)





    def compute_overshoot_point(self, start: Point2D, target: Point2D) -> Point2D:

        # [AI_SLOT_START: COMPUTE_BALLISTIC_OVERSHOOT]

        dx = target.x - start.x

        dy = target.y - start.y

        dist = math.hypot(dx, dy)

        if dist < 20.0:

            return Point2D(x=target.x, y=target.y)





        if abs(self.config.overshoot_ratio_max - self.config.overshoot_ratio_min) < 1e-12:

            alpha = self.config.overshoot_ratio_min

        else:

            alpha = self._rng.uniform(self.config.overshoot_ratio_min, self.config.overshoot_ratio_max)





        ux = dx / dist

        uy = dy / dist

        over_dist = alpha * dist

        return Point2D(

            x=target.x + (ux * over_dist),

            y=target.y + (uy * over_dist),

        )

        # [AI_SLOT_END: COMPUTE_BALLISTIC_OVERSHOOT]





    def apply_click_slip(self, click_point: Point2D) -> Point2D:

        # [AI_SLOT_START: APPLY_GAUSSIAN_CLICK_SLIP]

        dx = self._rng.gauss(0.0, self.config.slip_sigma_px)

        dy = self._rng.gauss(0.0, self.config.slip_sigma_px)

        dx_clamped = max(-3.0, min(3.0, dx))

        dy_clamped = max(-3.0, min(3.0, dy))

        return Point2D(

            x=click_point.x + dx_clamped,

            y=click_point.y + dy_clamped,

        )

        # [AI_SLOT_END: APPLY_GAUSSIAN_CLICK_SLIP]

    def generate_pre_click_stream(self, start: Point2D, target: Point2D, steps: int = 12) -> List[Point2D]:

        """Generates decelerating pre-click approach points eliminating zero-hover teleport clicks."""

        n = max(3, int(steps))

        over = self.compute_overshoot_point(start, target)

        stream: List[Point2D] = []

        for i in range(n - 2):

            t = (i + 1) / float(n - 2)

            ease = 1.0 - ((1.0 - t) ** 3)

            stream.append(

                Point2D(

                    x=start.x + (over.x - start.x) * ease,

                    y=start.y + (over.y - start.y) * ease,

                )

            )

        stream.append(self.apply_click_slip(target))

        stream.append(Point2D(x=target.x, y=target.y))

        return stream





    @staticmethod

    def compute_teleport_click_ratio(events: List[dict[str, float]]) -> float:

        """Computes fraction of clicks not preceded by nearby mousemove events."""

        clicks = [e for e in events if e.get("type") == 1.0]

        if not clicks:

            return 0.0

        teleports = sum(1 for c in clicks if c.get("pre_move_count", 0.0) < 2.0)

        return teleports / float(len(clicks))
