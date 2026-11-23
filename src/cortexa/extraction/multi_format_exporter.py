from __future__ import annotations





import csv
import json
import logging
import re
import sqlite3
from typing import Any, Dict, Iterable, List

_logger = logging.getLogger(__name__)





class MultiFormatAnalyticalExporter:

    """Streams extracted records to NDJSON, CSV, and SQLite analytical sinks."""





    def __init__(self) -> None:

        self._ready = True





    def export_ndjson(self, records: Iterable[Dict[str, Any]], output_file_path: str) -> int:

        # [AI_SLOT_START: STREAM_EXPORT_NDJSON]

        count = 0

        nl = chr(10)

        with open(output_file_path, "w", encoding="utf-8") as fh:

            for rec in records:

                fh.write(json.dumps(rec, ensure_ascii=False) + nl)

                count += 1

        return count

        # [AI_SLOT_END: STREAM_EXPORT_NDJSON]





    def export_csv(self, records: Iterable[Dict[str, Any]], output_file_path: str) -> int:
        # [AI_SLOT_START: EXPORT_STRUCTURED_CSV]
        rec_list = list(records)
        if not rec_list:
            with open(output_file_path, "w", encoding="utf-8", newline="") as fh:
                fh.write("")
            return 0

        fieldnames: List[str] = []
        seen_keys: set[str] = set()
        for rec in rec_list:
            for k in rec.keys():
                if k not in seen_keys:
                    seen_keys.add(k)
                    fieldnames.append(k)

        count = 0
        with open(output_file_path, "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames, restval="")
            writer.writeheader()
            for rec in rec_list:
                writer.writerow(rec)
                count += 1
        return count
        # [AI_SLOT_END: EXPORT_STRUCTURED_CSV]

    def export_sqlite(self, records: List[Dict[str, Any]], db_path: str, table_name: str = "extracted_records") -> int:

        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table_name):

            raise ValueError(f"Invalid SQLite table_name: {table_name!r}")

        if not records:

            return 0

        orig_keys: List[str] = []

        seen_keys: set[str] = set()

        for rec in records:

            for k in rec.keys():

                if k not in seen_keys:

                    seen_keys.add(k)

                    orig_keys.append(k)

        cols = [re.sub(r"[^a-zA-Z0-9_]", "_", k) for k in orig_keys]

        col_defs = ", ".join(f'"{c}" TEXT' for c in cols)

        placeholders = ", ".join("?" for _ in cols)

        conn = sqlite3.connect(db_path)

        try:

            conn.execute(f'CREATE TABLE IF NOT EXISTS "{table_name}" ({col_defs});')

            for rec in records:

                vals = [
                    json.dumps(rec.get(k)) if isinstance(rec.get(k), (dict, list)) else ("" if rec.get(k) is None else str(rec.get(k)))
                    for k in orig_keys
                ]

                conn.execute(f'INSERT INTO "{table_name}" VALUES ({placeholders});', vals)

            conn.commit()

        finally:

            conn.close()

        return len(records)





class EDGARPointInTimeAligner:

    """Eliminates quantitative look-ahead bias by aligning period_of_report_epoch with sec_dissemination_epoch."""





    def __init__(self) -> None:

        self._ready = True





    @staticmethod
    def align_edgar_filing(period_of_report_epoch: float, sec_dissemination_epoch: float, ticker: str = "AAPL") -> Dict[str, Any]:
        import math

        t_rep = float(period_of_report_epoch)
        t_dissem = float(sec_dissemination_epoch)
        finite_and_pos = math.isfinite(t_rep) and math.isfinite(t_dissem) and t_rep > 0.0 and t_dissem > 0.0
        knowledge_epoch = max(t_rep, t_dissem) if finite_and_pos else 0.0
        return {
            "ticker": ticker.upper(),
            "period_of_report_epoch": t_rep,
            "sec_dissemination_epoch": t_dissem,
            "knowledge_epoch": knowledge_epoch,
            "valid_for_backtest": finite_and_pos and (t_dissem >= t_rep),
        }

    @staticmethod
    def align_financial_dataset_point_in_time(
        filings: Iterable[Dict[str, Any]],
        as_of_date_epoch: float,
        ticker_field: str = "ticker",
        report_date_field: str = "period_of_report_epoch",
        filing_date_field: str = "sec_dissemination_epoch",
    ) -> List[Dict[str, Any]]:
        """Filters and aligns a dataset of SEC EDGAR filings for quantitative backtesting.
        
        Formal Mathematical Invariant (Zero Look-Ahead Bias):
        t_knowledge = max(t_report, t_dissemination)
        Valid for backtest iff:
          1. t_dissemination <= as_of_date_epoch (Filing occurred on or before cutoff date)
          2. t_dissemination >= t_report (Report period must precede or equal filing date)
          
        Any filing disseminated after as_of_date_epoch is strictly eliminated to prevent
        lookahead leakage in algorithmic backtesting and ML feature engineering.
        """
        import math

        aligned_dataset: List[Dict[str, Any]] = []
        as_of = float(as_of_date_epoch)
        if not math.isfinite(as_of):
            return aligned_dataset

        for filing in filings:
            try:
                t_rep = float(filing.get(report_date_field, 0.0))
                t_dissem = float(filing.get(filing_date_field, 0.0))
            except (ValueError, TypeError) as exc:
                _logger.debug("Skipping invalid EDGAR filing timestamp: %s", exc)
                continue

            if not math.isfinite(t_rep) or not math.isfinite(t_dissem) or t_rep <= 0.0 or t_dissem <= 0.0:
                continue

            if t_dissem > as_of:
                continue

            if t_dissem < t_rep:
                continue

            knowledge_epoch = max(t_rep, t_dissem)
            record = dict(filing)
            record["knowledge_epoch"] = knowledge_epoch
            record["valid_for_backtest"] = True
            record["as_of_date_epoch"] = as_of
            aligned_dataset.append(record)

        return aligned_dataset

    align_pit_records = align_financial_dataset_point_in_time
