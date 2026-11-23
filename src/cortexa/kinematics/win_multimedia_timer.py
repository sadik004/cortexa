from __future__ import annotations





import ctypes

import sys

import time

from typing import Any

from pydantic import BaseModel, Field





class TimerResolutionInfo(BaseModel):

    is_windows: bool

    resolution_requested_ms: int

    active: bool





class PrecisionSleepStats(BaseModel):

    target_ms: float

    actual_ms: float

    error_ms: float





class WindowsMultimediaTimer:

    """High-resolution 1ms multimedia timer & hybrid sleep/spin-wait engine."""





    def __init__(self, resolution_ms: int = 1) -> None:

        self.resolution_ms = max(1, int(resolution_ms))

        self.is_windows = sys.platform == "win32"

        self._active = False





    def activate(self) -> None:

        # [AI_SLOT_START: ACTIVATE_WINMM_TIMER]

        if self.is_windows and not self._active:

            winmm = getattr(ctypes, "windll", None)

            if winmm is not None and hasattr(winmm, "winmm"):

                winmm.winmm.timeBeginPeriod(self.resolution_ms)

        self._active = True

        # [AI_SLOT_END: ACTIVATE_WINMM_TIMER]





    def deactivate(self) -> None:

        # [AI_SLOT_START: DEACTIVATE_WINMM_TIMER]

        if self.is_windows and self._active:

            winmm = getattr(ctypes, "windll", None)

            if winmm is not None and hasattr(winmm, "winmm"):

                winmm.winmm.timeEndPeriod(self.resolution_ms)

        self._active = False

        # [AI_SLOT_END: DEACTIVATE_WINMM_TIMER]





    def sleep_ms(self, duration_ms: float) -> PrecisionSleepStats:

        # [AI_SLOT_START: HYBRID_PRECISION_SLEEP]

        start = time.perf_counter()

        if duration_ms <= 0.0:

            actual = (time.perf_counter() - start) * 1000.0

            return PrecisionSleepStats(

                target_ms=duration_ms,

                actual_ms=actual,

                error_ms=actual - max(0.0, duration_ms),

            )





        target_end = start + (duration_ms / 1000.0)

        if duration_ms > 2.0:

            coarse_sec = max(0.0, (duration_ms - 1.2) / 1000.0)

            if coarse_sec > 0.0:

                time.sleep(coarse_sec)





        while time.perf_counter() < target_end:

            pass





        actual_ms = (time.perf_counter() - start) * 1000.0

        return PrecisionSleepStats(

            target_ms=duration_ms,

            actual_ms=actual_ms,

            error_ms=actual_ms - duration_ms,

        )

        # [AI_SLOT_END: HYBRID_PRECISION_SLEEP]





    def __enter__(self) -> WindowsMultimediaTimer:

        self.activate()

        return self





    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:

        self.deactivate()

import math

import random





class CognitiveKeystrokeEngine:

    """Biometric keystroke synthesizer with QWERTY spatial distance, Weibull flight/dwell, adjacent typos, and ScanCodes."""





    QWERTY_POS = {

        "q": (0, 0), "w": (0, 1), "e": (0, 2), "r": (0, 3), "t": (0, 4),

        "y": (0, 5), "u": (0, 6), "i": (0, 7), "o": (0, 8), "p": (0, 9),

        "a": (1, 0), "s": (1, 1), "d": (1, 2), "f": (1, 3), "g": (1, 4),

        "h": (1, 5), "j": (1, 6), "k": (1, 7), "l": (1, 8),

        "z": (2, 0), "x": (2, 1), "c": (2, 2), "v": (2, 3), "b": (2, 4),

        "n": (2, 5), "m": (2, 6), " ": (3, 4),

    }

    ADJACENT_KEYS = {

        "a": ("q", "w", "s", "z"), "e": ("w", "r", "d"), "i": ("u", "o", "k"),

        "o": ("i", "p", "l"), "s": ("a", "w", "d", "x"), "t": ("r", "y", "g"),

    }

    SCAN_CODES = {"a": 0x1E, "s": 0x1F, "d": 0x20, "f": 0x21, "e": 0x12, "t": 0x14, " ": 0x39, "Backspace": 0x0E}





    def __init__(self, typo_probability: float = 0.04, seed: int = 12001) -> None:

        self.typo_probability = max(0.0, min(0.25, typo_probability))

        resolved_seed: Optional[int] = None if seed is None else int(seed)
        self._rng = random.Random(resolved_seed)





    def generate_keystroke_events(self, text: str) -> list[dict[str, float | str | int]]:

        events: list[dict[str, float | str | int]] = []

        cursor_ms = 0.0

        prev_char = " "

        for ch in text:

            low = ch.lower()

            p1 = self.QWERTY_POS.get(prev_char, (1, 4))

            p2 = self.QWERTY_POS.get(low, (1, 4))

            dist = math.hypot(p2[0] - p1[0], p2[1] - p1[1])

            flight_ms = max(20.0, 42.0 + (dist * 11.5) + self._rng.weibullvariate(18.0, 1.8))

            dwell_ms = max(15.0, 55.0 + self._rng.weibullvariate(22.0, 2.1))





            if low in self.ADJACENT_KEYS and self._rng.random() < self.typo_probability:

                wrong_key = self._rng.choice(self.ADJACENT_KEYS[low])

                cursor_ms += flight_ms

                events.append({"key": wrong_key, "event": "keydown", "timestamp_ms": cursor_ms, "scan_code": self.SCAN_CODES.get(wrong_key, 0x20)})

                cursor_ms += dwell_ms

                events.append({"key": wrong_key, "event": "keyup", "timestamp_ms": cursor_ms, "scan_code": self.SCAN_CODES.get(wrong_key, 0x20)})

                cursor_ms += 110.0

                events.append({"key": "Backspace", "event": "keydown", "timestamp_ms": cursor_ms, "scan_code": 0x0E})

                cursor_ms += 45.0

                events.append({"key": "Backspace", "event": "keyup", "timestamp_ms": cursor_ms, "scan_code": 0x0E})





            cursor_ms += flight_ms

            sc = self.SCAN_CODES.get(low, 0x1E)

            events.append({"key": ch, "event": "keydown", "timestamp_ms": cursor_ms, "scan_code": sc})

            cursor_ms += dwell_ms

            events.append({"key": ch, "event": "keyup", "timestamp_ms": cursor_ms, "scan_code": sc})

            prev_char = low

        return events


class Veil_CognitiveKeystrokeEngine:

    """

    Simulates human typing dynamics using QWERTY spatial distances, Weibull key-dwell times,

    probabilistic adjacent typos with backspace auto-correction, and OS Physical ScanCodes.

    """

    QWERTY_MAP = {

        '1': (-1, 0), '2': (-1, 1), '3': (-1, 2), '4': (-1, 3), '5': (-1, 4),

        '6': (-1, 5), '7': (-1, 6), '8': (-1, 7), '9': (-1, 8), '0': (-1, 9),

        'q': (0, 0), 'w': (0, 1), 'e': (0, 2), 'r': (0, 3), 't': (0, 4),

        'y': (0, 5), 'u': (0, 6), 'i': (0, 7), 'o': (0, 8), 'p': (0, 9),

        'a': (1, 0), 's': (1, 1), 'd': (1, 2), 'f': (1, 3), 'g': (1, 4),

        'h': (1, 5), 'j': (1, 6), 'k': (1, 7), 'l': (1, 8),

        'z': (2, 0), 'x': (2, 1), 'c': (2, 2), 'v': (2, 3), 'b': (2, 4),

        'n': (2, 5), 'm': (2, 6), ',': (2, 7), '.': (2, 8), '/': (2, 9),

        ' ': (3, 4),

    }

    ADJACENT_KEYS = {

        'a': ['q', 'w', 's', 'z'], 'b': ['v', 'g', 'h', 'n'], 'c': ['x', 'd', 'f', 'v'],

        'd': ['e', 'r', 's', 'f', 'c'], 'e': ['w', 'r', 'd', '3', '4'], 'f': ['r', 't', 'd', 'g', 'v'],

        'g': ['t', 'y', 'f', 'h', 'b'], 'h': ['y', 'u', 'g', 'j', 'n'], 'i': ['u', 'o', 'k', '8', '9'],

        'j': ['u', 'i', 'h', 'k', 'm'], 'k': ['i', 'o', 'j', 'l'], 'l': ['o', 'p', 'k'],

        'm': ['n', 'j', 'k'], 'n': ['b', 'h', 'j', 'm'], 'o': ['i', 'p', 'l', '9', '0'],

        'p': ['o', 'l', '0'], 'q': ['w', '1', '2', 'a'], 'r': ['e', 't', 'f', '4', '5'],

        's': ['w', 'e', 'a', 'd', 'z', 'x'], 't': ['r', 'y', 'g', '5', '6'], 'u': ['y', 'i', 'h', '7', '8'],

        'v': ['c', 'f', 'g', 'b'], 'w': ['q', 'e', 's', '2', '3'], 'x': ['z', 's', 'd', 'c'],

        'y': ['t', 'u', 'h', '6', '7'], 'z': ['a', 's', 'x'],

    }

    _SPECIAL_KEYCODES: Dict[str, Tuple[str, int]] = {

        ' ': ('Space', 32),

        '\n': ('Enter', 13),

        '\t': ('Tab', 9),

        '.': ('Period', 190),

        ',': ('Comma', 188),

        '/': ('Slash', 191),

        ';': ('Semicolon', 186),

        "'": ('Quote', 222),

        '"': ('Quote', 222),

        '-': ('Minus', 189),

        '=': ('Equal', 187),

    }

    def __init__(self, base_wpm: float = 65.0, typo_probability: float = 0.05, seed: Optional[int] = None):

        self.base_wpm = max(15.0, float(base_wpm))

        self.typo_probability = max(0.0, min(1.0, float(typo_probability)))

        self.seed = seed

        resolved_seed: Optional[int] = None if seed is None else int(seed)
        self._rng = random.Random(resolved_seed)

    @classmethod

    def _resolve_keycode(cls, ch: str) -> Tuple[str, int]:

        if ch.isalpha():

            u = ch.upper()

            return f"Key{u}", ord(u)

        if ch.isdigit():

            return f"Digit{ch}", ord(ch)

        if ch in cls._SPECIAL_KEYCODES:

            return cls._SPECIAL_KEYCODES[ch]

        return "Period", ord(ch[0]) if ch else 32

    def _get_key_distance(self, k1: str, k2: str) -> float:

        p1 = self.QWERTY_MAP.get(k1.lower(), (1, 4))

        p2 = self.QWERTY_MAP.get(k2.lower(), (1, 4))

        return math.sqrt((p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2)

    def generate_human_keystroke_plan(self, text: str) -> List[Dict[str, Any]]:

        plan: List[Dict[str, Any]] = []

        last_key = 'a'

        wpm_factor = 65.0 / max(15.0, float(self.base_wpm))

        for char in text:

            if char in (' ', '.', ',', '\n') or self._rng.random() < 0.08:

                plan.append({'action': 'pause', 'duration': self._rng.uniform(0.18, 0.45) * wpm_factor})

            if char.lower() in self.ADJACENT_KEYS and self._rng.random() < self.typo_probability:

                wrong_char = self._rng.choice(self.ADJACENT_KEYS[char.lower()])

                w_code, w_kc = self._resolve_keycode(wrong_char)

                plan.append({

                    'action': 'type',

                    'key': wrong_char,

                    'code': w_code,

                    'keyCode': w_kc,

                    'delay': (0.025 + self._rng.weibullvariate(0.065, 2.1)) * wpm_factor,

                    'is_typo': True,

                })

                plan.append({'action': 'pause', 'duration': self._rng.uniform(0.12, 0.28) * wpm_factor})

                plan.append({

                    'action': 'backspace',

                    'key': 'Backspace',

                    'code': 'Backspace',

                    'keyCode': 8,

                    'delay': self._rng.uniform(0.06, 0.12) * wpm_factor,

                })

            dist = self._get_key_distance(last_key, char)

            scale = (0.062 + 0.0025 * dist) * wpm_factor

            flight_delay = 0.028 + self._rng.weibullvariate(scale, 2.1)

            c_code, c_kc = self._resolve_keycode(char)

            plan.append({

                'action': 'type',

                'key': char,

                'code': c_code,

                'keyCode': c_kc,

                'delay': flight_delay,

                'is_typo': False,

            })

            last_key = char

        return plan
