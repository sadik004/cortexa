"""Linguistic Keystroke Dynamics Engine with Dhakal QWERTY Distance & Weibull Flight/Dwell Latencies."""
from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Tuple


class WeibullKeystrokeEngine:
    """Models human typing cadence using 2D QWERTY digraph geometry and Weibull distributions."""

    QWERTY_LAYOUT: Dict[str, Tuple[float, float]] = {
        "1": (0.0, -1.0), "2": (1.0, -1.0), "3": (2.0, -1.0), "4": (3.0, -1.0), "5": (4.0, -1.0),
        "6": (5.0, -1.0), "7": (6.0, -1.0), "8": (7.0, -1.0), "9": (8.0, -1.0), "0": (9.0, -1.0),
        "q": (0.0, 0.0), "w": (1.0, 0.0), "e": (2.0, 0.0), "r": (3.0, 0.0), "t": (4.0, 0.0),
        "y": (5.0, 0.0), "u": (6.0, 0.0), "i": (7.0, 0.0), "o": (8.0, 0.0), "p": (9.0, 0.0),
        "a": (0.25, 1.0), "s": (1.25, 1.0), "d": (2.25, 1.0), "f": (3.25, 1.0), "g": (4.25, 1.0),
        "h": (5.25, 1.0), "j": (6.25, 1.0), "k": (7.25, 1.0), "l": (8.25, 1.0),
        "z": (0.75, 2.0), "x": (1.75, 2.0), "c": (2.75, 2.0), "v": (3.75, 2.0), "b": (4.75, 2.0),
        "n": (5.75, 2.0), "m": (6.75, 2.0), " ": (4.5, 3.0),
    }

    def __init__(self, w_shape: float = 1.5, w_scale: float = 105.0, seed: Optional[int] = None) -> None:
        if w_shape <= 0.0 or w_scale <= 0.0:
            raise ValueError("Weibull shape and scale must be strictly positive")
        self.w_shape = float(w_shape)
        self.w_scale = float(w_scale)
        self.seed = seed

    def get_qwerty_distance(self, char1: str, char2: str) -> float:
        c1, c2 = (char1 or " ").lower(), (char2 or " ").lower()
        if c1 in self.QWERTY_LAYOUT and c2 in self.QWERTY_LAYOUT:
            p1, p2 = self.QWERTY_LAYOUT[c1], self.QWERTY_LAYOUT[c2]
            return round(math.hypot(p1[0] - p2[0], p1[1] - p2[1]), 4)
        return 2.1

    def generate_typing_sequence(self, text: str, seed: Optional[int] = None) -> List[Dict[str, Any]]:
        use_seed = seed if seed is not None else self.seed
        rng = random.Random(use_seed)
        events: List[Dict[str, Any]] = []
        current_time_ms = 0
        weibull = rng.weibullvariate
        w_shape = self.w_shape
        w_scale = self.w_scale
        get_dist = self.get_qwerty_distance
        special_shifted = set("!@#$%^&*()_+{}|:\"<>?")

        last_keydown_ms = -1
        for idx, char in enumerate(text):
            prev_char = text[idx - 1] if idx > 0 else " "
            dist = get_dist(prev_char, char)
            shift_penalty = 1.18 if (char.isupper() or char in special_shifted) else 1.0
            scale_mod = w_scale * (0.60 + 0.12 * dist) * shift_penalty

            dwell_time = max(25, int(weibull(w_scale * 0.78 * shift_penalty, w_shape)))
            if idx == 0:
                flight_time = max(15, int(weibull(scale_mod * 0.88, w_shape)))
                keydown_ts = current_time_ms + flight_time
            else:
                raw_flight = int(round(weibull(scale_mod * 0.88, w_shape) - 32.0))
                if raw_flight < 0:
                    min_rollover = max(-35, (last_keydown_ms + 8) - current_time_ms)
                    flight_time = max(min_rollover, raw_flight)
                else:
                    flight_time = max(8, raw_flight)
                keydown_ts = current_time_ms + flight_time

            keyup_ts = keydown_ts + dwell_time
            last_keydown_ms = keydown_ts
            current_time_ms = max(current_time_ms, keyup_ts)

            events.append({
                "key": char,
                "event": "keydown",
                "timestamp_ms": keydown_ts,
                "dwell_ms": dwell_time,
                "flight_ms": flight_time,
                "digraph_distance": dist,
            })
            events.append({
                "key": char,
                "event": "keyup",
                "timestamp_ms": keyup_ts,
                "dwell_ms": dwell_time,
                "flight_ms": flight_time,
                "digraph_distance": dist,
            })
        events.sort(key=lambda e: (e["timestamp_ms"], 0 if e["event"] == "keydown" else 1))
        return events

