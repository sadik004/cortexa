"""Pre-Click Hover Hesitation, Kernel uinput/USB-HID Bridge & DOM Event Telemetry Guard."""
from __future__ import annotations

from dataclasses import dataclass
import math
import random
import struct
from typing import List, Sequence, Tuple


@dataclass(frozen=True)
class HoverMicroTremorPoint:
    x: float
    y: float
    timestamp_ms: float
    event_type: str  # "mousemove" | "mousedown" | "mouseup" | "click"


class PowerHandHardwareBridge:
    """Generates pre-click hover hesitation micro-tremors, 24-byte Linux uinput packets, and 3-byte USB HID reports."""

    EV_SYN = 0x00
    EV_KEY = 0x01
    EV_REL = 0x02
    REL_X = 0x00
    REL_Y = 0x01

    def __init__(self, seed: int = 42069) -> None:
        self._rng = random.Random(seed)

    @staticmethod
    def _sanitize_delta(val: float, limit: int) -> int:
        if math.isnan(val) or math.isinf(val):
            return 0
        return max(-limit, min(limit, int(round(val))))

    def serialize_hid_report(self, dx: float, dy: float, buttons: int = 0) -> bytes:
        dx_b = self._sanitize_delta(dx, 127) & 0xFF
        dy_b = self._sanitize_delta(dy, 127) & 0xFF
        return bytes([buttons & 0x07, dx_b, dy_b])

    def serialize_uinput_move_frame(
        self, dx: float, dy: float, timestamp_sec: float = 1700000000.0
    ) -> bytes:
        sec = int(timestamp_sec)
        usec = int((timestamp_sec - sec) * 1_000_000)
        dx_i = self._sanitize_delta(dx, 32767)
        dy_i = self._sanitize_delta(dy, 32767)
        ev_x = struct.pack("<QQHHi", sec, usec, self.EV_REL, self.REL_X, dx_i)
        ev_y = struct.pack("<QQHHi", sec, usec, self.EV_REL, self.REL_Y, dy_i)
        ev_syn = struct.pack("<QQHHi", sec, usec, self.EV_SYN, 0, 0)
        return ev_x + ev_y + ev_syn

    def generate_preclick_hover_sequence(
        self,
        target_x: float,
        target_y: float,
        start_time_ms: float = 0.0,
        tremor_steps: int = 5,
    ) -> List[HoverMicroTremorPoint]:
        steps = max(3, int(tremor_steps))
        seq: List[HoverMicroTremorPoint] = []
        t = float(start_time_ms)
        for _ in range(steps):
            t += self._rng.uniform(9.0, 18.0)
            jx = target_x + self._rng.gauss(0.0, 0.65)
            jy = target_y + self._rng.gauss(0.0, 0.65)
            seq.append(
                HoverMicroTremorPoint(
                    x=round(jx, 3),
                    y=round(jy, 3),
                    timestamp_ms=round(t, 3),
                    event_type="mousemove",
                )
            )
        dwell_down = self._rng.uniform(42.0, 95.0)
        t += dwell_down
        seq.append(
            HoverMicroTremorPoint(
                x=round(target_x, 3),
                y=round(target_y, 3),
                timestamp_ms=round(t, 3),
                event_type="mousedown",
            )
        )
        hold_ms = self._rng.uniform(55.0, 115.0)
        t += hold_ms
        seq.append(
            HoverMicroTremorPoint(
                x=round(target_x, 3),
                y=round(target_y, 3),
                timestamp_ms=round(t, 3),
                event_type="mouseup",
            )
        )
        seq.append(
            HoverMicroTremorPoint(
                x=round(target_x, 3),
                y=round(target_y, 3),
                timestamp_ms=round(t + 1.5, 3),
                event_type="click",
            )
        )
        return seq

    @staticmethod
    def verify_zero_teleportation(
        events: Sequence[HoverMicroTremorPoint],
    ) -> Tuple[bool, float]:
        if len(events) < 4:
            return False, 1.0
        move_count = sum(1 for e in events if e.event_type == "mousemove")
        if move_count == 0 or events[-1].event_type != "click":
            return False, 1.0
        duration = events[-1].timestamp_ms - events[0].timestamp_ms
        return (duration >= 80.0), 0.0 if duration >= 80.0 else 1.0

