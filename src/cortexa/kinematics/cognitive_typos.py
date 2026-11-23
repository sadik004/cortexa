"""Cognitive Typo Injection, Delayed Recognition Lag, and Backspace Self-Correction Engine."""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional

from cortexa.kinematics.keystroke_dynamics import WeibullKeystrokeEngine


class CognitiveTypoEngine(WeibullKeystrokeEngine):
    """Generates human keystroke plans with adjacent-key slips and Backspace self-correction."""

    ADJACENT_KEYS: Dict[str, str] = {
        "q": "wa", "w": "qes", "e": "wrd", "r": "etf", "t": "ryg", "y": "tuh", "u": "yij", "i": "uok", "o": "ipl", "p": "ol",
        "a": "qwsz", "s": "awedxz", "d": "serfcx", "f": "drtgvc", "g": "ftyhbv", "h": "gyujnb", "j": "huikmn", "k": "jiolm", "l": "kop",
        "z": "asx", "x": "zsdc", "c": "xdfv", "v": "cfgb", "b": "vghn", "n": "bhjm", "m": "njk",
    }

    def __init__(
        self,
        base_wpm: float = 65.0,
        typo_probability: float = 0.04,
        seed: Optional[int] = None,
    ) -> None:
        if not (0.0 <= float(typo_probability) <= 0.35):
            raise ValueError("typo_probability must be in [0.0, 0.35]")
        w_scale = max(35.0, min(220.0, 105.0 * (65.0 / max(20.0, float(base_wpm)))))
        super().__init__(w_shape=1.5, w_scale=w_scale, seed=seed)
        self.base_wpm = float(base_wpm)
        self.typo_probability = float(typo_probability)

    def generate_human_keystroke_plan(self, text: str, seed: Optional[int] = None) -> List[Dict[str, Any]]:
        use_seed = seed if seed is not None else self.seed
        rng = random.Random(use_seed)
        events: List[Dict[str, Any]] = []
        current_time_ms = 0
        prev_char = " "
        get_dist = self.get_qwerty_distance
        w_scale = self.w_scale
        w_shape = self.w_shape
        weibull = rng.weibullvariate
        randint = rng.randint
        random_val = rng.random
        choice = rng.choice
        adj_keys = self.ADJACENT_KEYS
        typo_prob = self.typo_probability

        def _append_key(k: str, extra_pause_ms: int = 0, is_correction: bool = False) -> None:
            nonlocal current_time_ms, prev_char
            dist = get_dist(prev_char, k if len(k) == 1 else "p")
            scale_mod = w_scale * (0.60 + 0.12 * dist)
            dwell = max(18, int(weibull(scale_mod * 0.78, w_shape)))
            flight = max(22, int(weibull(scale_mod * 0.88, w_shape))) + extra_pause_ms

            current_time_ms += flight
            events.append({
                "key": k,
                "event": "keydown",
                "timestamp_ms": current_time_ms,
                "dwell_ms": dwell,
                "flight_ms": flight,
                "is_correction": is_correction,
            })
            current_time_ms += dwell
            events.append({
                "key": k,
                "event": "keyup",
                "timestamp_ms": current_time_ms,
                "dwell_ms": dwell,
                "flight_ms": flight,
                "is_correction": is_correction,
            })
            if len(k) == 1:
                prev_char = k

        for ch in text:
            low = ch.lower()
            if low in adj_keys and typo_prob > 0.0 and random_val() < typo_prob:
                neighbors = adj_keys[low]
                wrong_ch = choice(neighbors)
                if ch.isupper():
                    wrong_ch = wrong_ch.upper()
                _append_key(wrong_ch, extra_pause_ms=0, is_correction=False)
                cog_lag = randint(200, 320)
                _append_key("Backspace", extra_pause_ms=cog_lag, is_correction=True)
                _append_key(ch, extra_pause_ms=randint(35, 85), is_correction=True)
            else:
                _append_key(ch, extra_pause_ms=0, is_correction=False)

        return events

    @staticmethod
    def reconstruct_final_text(events: List[Dict[str, Any]]) -> str:
        buf: List[str] = []
        for ev in events:
            if ev.get("event") != "keydown":
                continue
            k = str(ev.get("key", ""))
            if k == "Backspace":
                if buf:
                    buf.pop()
            elif len(k) == 1:
                buf.append(k)
        return "".join(buf)

