"""Pre-Click Deceleration Dip, Hover Dwell, Mousedown/Mouseup Hold & Anti-Teleport Auditor."""
from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

from cortexa.kinematics.mouse_trajectory import MinimumJerkFittsPlanner
from cortexa.kinematics.physiological_tremor import PhysiologicalTremorEngine


class PreClickStreamGenerator:
    """Synthesizes complete human pre-click mousemove approach, deceleration dip, hover dwell, and click lifecycle."""

    def __init__(self, seed: Optional[int] = None) -> None:
        self.seed = seed
        self._rng = random.Random(seed)
        self._planner = MinimumJerkFittsPlanner(seed=seed)
        self._tremor = PhysiologicalTremorEngine(seed=seed)
        self._stream_pool: Dict[Tuple[float, float, float, float, int], List[List[Dict[str, Any]]]] = {}
        self._stream_idx: Dict[Tuple[float, float, float, float, int], int] = {}

    def sample_target_point_in_box(
        self,
        bbox: Tuple[float, float, float, float],
        seed: Optional[int] = None,
    ) -> Tuple[float, float]:
        rng = self._rng if seed is None else random.Random(seed)
        bx, by, bw, bh = float(bbox[0]), float(bbox[1]), max(4.0, float(bbox[2])), max(4.0, float(bbox[3]))
        cx, cy = bx + bw * 0.5, by + bh * 0.5
        ox = max(-bw * 0.30, min(bw * 0.30, rng.gauss(0.0, bw * 0.14)))
        oy = max(-bh * 0.30, min(bh * 0.30, rng.gauss(0.0, bh * 0.14)))
        return (round(cx + ox, 3), round(cy + oy, 3))

    def generate_pre_click_stream(
        self,
        start: Tuple[float, float] = (0.0, 0.0),
        end: Optional[Tuple[float, float]] = None,
        steps: int = 24,
        seed: Optional[int] = None,
        *,
        target_bbox: Optional[Tuple[float, float, float, float]] = None,
    ) -> List[Dict[str, Any]]:
        has_cache_key = seed is None and target_bbox is None and end is not None
        if has_cache_key:
            cache_key = (float(start[0]), float(start[1]), float(end[0]), float(end[1]), int(steps))
            bucket = self._stream_pool.get(cache_key)
            if bucket is not None and len(bucket) >= 16:
                idx = self._stream_idx[cache_key]
                self._stream_idx[cache_key] = (idx + 1) % 16
                return bucket[idx]

        rng = self._rng if seed is None else random.Random(seed)

        if target_bbox is not None:
            dest = self.sample_target_point_in_box(target_bbox, seed=seed)
            width = max(8.0, float(target_bbox[2]))
        else:
            dest = end if end is not None else (100.0, 100.0)
            width = 24.0

        raw_pts = self._planner.generate_trajectory(start=start, end=dest, target_width_px=width, steps=steps, seed=seed)
        n = len(raw_pts)
        dip_start_idx = max(1, int(n * 0.85))
        random_f = rng.random
        stream: List[Dict[str, Any]] = [None] * (n + 3)

        times_ms: List[float] = [0.0] * n
        prev_t = raw_pts[0].t_sec if n > 0 else 0.0
        t_ms = 0.0
        for idx in range(1, n):
            pt = raw_pts[idx]
            base_dt_ms = max(2.0, (pt.t_sec - prev_t) * 1000.0)
            if idx >= dip_start_idx:
                base_dt_ms *= (1.38 + 0.27 * random_f())
            t_ms += base_dt_ms
            prev_t = pt.t_sec
            times_ms[idx] = t_ms

        offsets = self._tremor.generate_tremor_offsets([tms / 1000.0 for tms in times_ms], seed=seed)

        stream[0] = {
            "type": "mousemove",
            "x": raw_pts[0].x,
            "y": raw_pts[0].y,
            "step": 0,
            "t_ms": 0.0,
            "phase": raw_pts[0].phase,
        }

        for idx in range(1, n):
            pt = raw_pts[idx]
            ox, oy = offsets[idx]
            stream[idx] = {
                "type": "mousemove",
                "x": pt.x + ox,
                "y": pt.y + oy,
                "step": idx,
                "t_ms": round(times_ms[idx], 2),
                "phase": "deceleration_dip" if idx >= dip_start_idx else pt.phase,
            }

        hover_dwell_ms = round(38.0 + 54.0 * random_f(), 2)
        t_ms += hover_dwell_ms
        down_x = round(float(dest[0]) + rng.gauss(0.0, 0.22), 3)
        down_y = round(float(dest[1]) + rng.gauss(0.0, 0.22), 3)
        stream[n] = {
            "type": "mousedown",
            "x": down_x,
            "y": down_y,
            "step": n,
            "t_ms": round(t_ms, 2),
            "hover_dwell_ms": hover_dwell_ms,
        }

        hold_ms = round(48.0 + 64.0 * random_f(), 2)
        t_ms += hold_ms
        up_x = round(down_x + rng.gauss(0.0, 0.25), 3)
        up_y = round(down_y + rng.gauss(0.0, 0.25), 3)
        stream[n + 1] = {
            "type": "mouseup",
            "x": up_x,
            "y": up_y,
            "step": n + 1,
            "t_ms": round(t_ms, 2),
            "hold_ms": hold_ms,
        }
        click_offset_ms = round(1.5 + 4.5 * random_f(), 2)
        t_ms += click_offset_ms
        stream[n + 2] = {
            "type": "click",
            "x": up_x,
            "y": up_y,
            "step": n + 2,
            "t_ms": round(t_ms, 2),
            "hold_ms": hold_ms,
        }

        if has_cache_key:
            bucket = self._stream_pool.setdefault(cache_key, [])
            if len(bucket) < 16:
                bucket.append(stream)
                self._stream_idx[cache_key] = 0

        return stream


def compute_teleport_click_ratio(events: Sequence[Dict[str, Any]]) -> float:
    clicks = 0
    teleports = 0
    move_count = 0
    mousedown_seen = False

    for ev in events:
        ev_type = str(ev.get("type", ""))
        if ev_type == "mousemove":
            move_count += 1
        elif ev_type == "mousedown":
            mousedown_seen = True
        elif ev_type == "click":
            clicks += 1
            if move_count < 5 or not mousedown_seen:
                teleports += 1
            move_count = 0
            mousedown_seen = False

    if clicks == 0:
        return 0.0
    return round(teleports / clicks, 4)
