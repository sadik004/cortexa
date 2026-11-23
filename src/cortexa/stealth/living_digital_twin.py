# File: E:\Cortexa\src\cortexa\stealth\living_digital_twin.py
from __future__ import annotations

import contextlib
from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from typing import Any, Dict, List, Optional, Union

from cortexa.stealth.coherent_profiles import CoherentDeviceProfile, CoherentProfileLoader


@dataclass
class LivingDigitalTwin:
    persona_id: str
    profile_id: str
    canvas_seed: int
    typing_wpm_mean: float
    cursor_sigma: float
    created_at_epoch: float
    last_active_epoch: float
    visit_count: int = 1
    cookies: List[Dict[str, Any]] = field(default_factory=list)
    local_storage: Dict[str, Dict[str, str]] = field(default_factory=dict)

    @property
    def hardware_profile(self) -> CoherentDeviceProfile:
        return CoherentProfileLoader.get_profile(self.profile_id)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class LivingDigitalTwinManager:
    """SQLite WAL-backed vault for persistent, aged digital twin personas."""

    def __init__(self, db_path: Union[str, Path] = "E:/Cortexa/data/cortexa_twins.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with contextlib.closing(sqlite3.connect(self.db_path, timeout=10.0)) as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS digital_twins (
                    persona_id TEXT PRIMARY KEY,
                    profile_id TEXT NOT NULL,
                    canvas_seed INTEGER NOT NULL,
                    typing_wpm_mean REAL NOT NULL,
                    cursor_sigma REAL NOT NULL,
                    created_at_epoch REAL NOT NULL,
                    last_active_epoch REAL NOT NULL,
                    visit_count INTEGER NOT NULL,
                    cookies_json TEXT NOT NULL,
                    local_storage_json TEXT NOT NULL
                );
                """
            )

    def get_or_create_twin(self, persona_id: str, age_days: int = 14) -> LivingDigitalTwin:
        pid = persona_id.strip()
        with contextlib.closing(sqlite3.connect(self.db_path, timeout=10.0)) as conn:
            cur = conn.execute(
                """
                SELECT profile_id, canvas_seed, typing_wpm_mean, cursor_sigma,
                       created_at_epoch, last_active_epoch, visit_count,
                       cookies_json, local_storage_json
                FROM digital_twins
                WHERE persona_id = ?;
                """,
                (pid,),
            )
            row = cur.fetchone()

        if row is not None:
            return LivingDigitalTwin(
                persona_id=pid,
                profile_id=row[0],
                canvas_seed=int(row[1]),
                typing_wpm_mean=float(row[2]),
                cursor_sigma=float(row[3]),
                created_at_epoch=float(row[4]),
                last_active_epoch=float(row[5]),
                visit_count=int(row[6]),
                cookies=json.loads(row[7]),
                local_storage=json.loads(row[8]),
            )

        profile = CoherentProfileLoader.select_deterministic(pid)
        digest = hashlib.sha256(pid.encode("utf-8")).digest()
        canvas_seed = int.from_bytes(digest[:4], "big")

        wpm_frac = int.from_bytes(digest[4:6], "big") / 65535.0
        typing_wpm_mean = round(52.0 + wpm_frac * (86.0 - 52.0), 2)

        sigma_frac = int.from_bytes(digest[6:8], "big") / 65535.0
        cursor_sigma = round(0.18 + sigma_frac * (0.32 - 0.18), 4)

        now = time.time()
        created_at_epoch = now - max(1, age_days) * 86400.0

        consent_cookie = {
            "name": "cookie_consent",
            "value": "accepted",
            "domain": ".consent.example.com",
            "path": "/",
        }

        twin = LivingDigitalTwin(
            persona_id=pid,
            profile_id=profile.profile_id,
            canvas_seed=canvas_seed,
            typing_wpm_mean=typing_wpm_mean,
            cursor_sigma=cursor_sigma,
            created_at_epoch=created_at_epoch,
            last_active_epoch=now,
            visit_count=1,
            cookies=[consent_cookie],
            local_storage={},
        )
        self.save_twin(twin)
        return twin

    def save_twin(self, twin: LivingDigitalTwin) -> None:
        cookies_json = json.dumps(twin.cookies)
        local_storage_json = json.dumps(twin.local_storage)
        with contextlib.closing(sqlite3.connect(self.db_path, timeout=10.0)) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO digital_twins (
                        persona_id, profile_id, canvas_seed, typing_wpm_mean,
                        cursor_sigma, created_at_epoch, last_active_epoch,
                        visit_count, cookies_json, local_storage_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(persona_id) DO UPDATE SET
                        profile_id = excluded.profile_id,
                        canvas_seed = excluded.canvas_seed,
                        typing_wpm_mean = excluded.typing_wpm_mean,
                        cursor_sigma = excluded.cursor_sigma,
                        created_at_epoch = excluded.created_at_epoch,
                        last_active_epoch = excluded.last_active_epoch,
                        visit_count = excluded.visit_count,
                        cookies_json = excluded.cookies_json,
                        local_storage_json = excluded.local_storage_json;
                    """,
                    (
                        twin.persona_id,
                        twin.profile_id,
                        twin.canvas_seed,
                        twin.typing_wpm_mean,
                        twin.cursor_sigma,
                        twin.created_at_epoch,
                        twin.last_active_epoch,
                        twin.visit_count,
                        cookies_json,
                        local_storage_json,
                    ),
                )

