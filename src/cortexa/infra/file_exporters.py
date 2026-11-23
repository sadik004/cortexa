"""O(1) Streaming JSONL/CSV Exporter & Zero-Pitch Locked Client Preview Generator."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence


class StreamingAndPreviewExporter:
    """Streams records to JSONL/CSV in O(1) memory and builds locked Proof-of-Value client preview files."""

    def __init__(self, jsonl_path: Optional[str | Path] = None, csv_path: Optional[str | Path] = None) -> None:
        self.jsonl_path = Path(jsonl_path) if jsonl_path else None
        self.csv_path = Path(csv_path) if csv_path else None
        if self.jsonl_path:
            self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)
        if self.csv_path:
            self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        self._csv_header_fields: Optional[List[str]] = None
        self.records_written = 0

    def append_record(self, record: Mapping[str, Any]) -> int:
        rec_dict = dict(record)
        if self.jsonl_path:
            with self.jsonl_path.open("a", encoding="utf-8") as jf:
                jf.write(json.dumps(rec_dict, ensure_ascii=False, default=str) + "\n")
        if self.csv_path:
            if self._csv_header_fields is None:
                self._csv_header_fields = list(rec_dict.keys())
                with self.csv_path.open("w", encoding="utf-8", newline="") as cf:
                    writer = csv.DictWriter(cf, fieldnames=self._csv_header_fields)
                    writer.writeheader()
                    writer.writerow({k: rec_dict.get(k, "") for k in self._csv_header_fields})
            else:
                new_keys = [k for k in rec_dict.keys() if k not in self._csv_header_fields]
                if new_keys:
                    # Schema evolution: expand CSV header with newly discovered late keys without dropping columns
                    existing_rows: List[Dict[str, Any]] = []
                    if self.csv_path.exists():
                        with self.csv_path.open("r", encoding="utf-8", newline="") as rf:
                            existing_rows = list(csv.DictReader(rf))
                    self._csv_header_fields.extend(new_keys)
                    with self.csv_path.open("w", encoding="utf-8", newline="") as wf:
                        writer = csv.DictWriter(wf, fieldnames=self._csv_header_fields)
                        writer.writeheader()
                        for erow in existing_rows:
                            writer.writerow({k: erow.get(k, "") for k in self._csv_header_fields})
                        writer.writerow({k: rec_dict.get(k, "") for k in self._csv_header_fields})
                else:
                    with self.csv_path.open("a", encoding="utf-8", newline="") as cf:
                        writer = csv.DictWriter(cf, fieldnames=self._csv_header_fields)
                        writer.writerow({k: rec_dict.get(k, "") for k in self._csv_header_fields})
        self.records_written += 1
        return self.records_written

    def export_csv(self, records: Sequence[Mapping[str, Any]]) -> Optional[Path]:
        """Exports a sequence of heterogeneous dictionaries to CSV collecting the union of all keys."""
        if not self.csv_path:
            return None
        rows = [dict(r) for r in records]
        union_fields = list(dict.fromkeys(k for r in rows for k in r.keys()))
        self._csv_header_fields = union_fields
        with self.csv_path.open("w", encoding="utf-8", newline="") as cf:
            if union_fields:
                writer = csv.DictWriter(cf, fieldnames=union_fields)
                writer.writeheader()
                for row in rows:
                    writer.writerow({k: row.get(k, "") for k in union_fields})
        self.records_written += len(rows)
        return self.csv_path

    @staticmethod
    def mask_sensitive_value(val: Any) -> str:
        s = str(val or "").strip()
        if not s:
            return ""
        if "@" in s:
            local, _, dom = s.partition("@")
            prefix = local[:2] if len(local) >= 2 else local[:1]
            return f"{prefix}***@{dom}"
        if len(s) <= 3:
            return s[:1] + "**"
        return s[:2] + "***"

    @classmethod
    def generate_locked_client_preview(
        cls,
        records: Sequence[Mapping[str, Any]],
        visible_rows: int = 15,
        max_total_rows: int = 50,
        unmasked_keys: Sequence[str] = ("id", "company", "title", "name", "category"),
    ) -> List[Dict[str, Any]]:
        # [AI_SLOT_START: GENERATE_LOCKED_PROOF_OF_VALUE_PREVIEW]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Keep the first `visible_rows` records 100% intact with `"_preview_locked": False`.
        # 2. For rows from `visible_rows` up to `max_total_rows`, preserve `unmasked_keys` so the client sees real entities, but mask all other fields (emails, phones, prices, URLs) via `mask_sensitive_value` and set `"_preview_locked": True`.
        vis = max(0, int(visible_rows))
        cap = max(vis, int(max_total_rows))
        keep_open = {k.lower() for k in unmasked_keys}
        preview: List[Dict[str, Any]] = []

        for idx, rec in enumerate(list(records)[:cap]):
            row = dict(rec)
            if idx < vis:
                row["_preview_locked"] = False
                preview.append(row)
            else:
                masked_row: Dict[str, Any] = {}
                for k, v in row.items():
                    if k.lower() in keep_open:
                        masked_row[k] = v
                    else:
                        masked_row[k] = cls.mask_sensitive_value(v)
                masked_row["_preview_locked"] = True
                preview.append(masked_row)
        return preview
        # [AI_SLOT_END: GENERATE_LOCKED_PROOF_OF_VALUE_PREVIEW]

