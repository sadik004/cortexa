"""Prometheus OpenMetrics 1.0 Exposition Registry & W3C Trace-Context OpenTelemetry Tracer."""

from __future__ import annotations

from dataclasses import dataclass
import os
import time
from typing import Dict, List


@dataclass
class TraceSpan:
    trace_id: str
    span_id: str
    traceparent: str
    operation: str
    started_at: float
    duration_ms: float = 0.0
    success: bool = True


class PrometheusAndOTelRegistry:
    """Tracks real error rates, latency histograms, W3C traceparent spans, and Prometheus OpenMetrics text."""

    def __init__(self) -> None:
        self.counters: Dict[str, int] = {"requests_total": 0, "requests_failed": 0}
        self.durations_ms: List[float] = []
        self.spans: Dict[str, TraceSpan] = {}

    def start_span(self, operation: str) -> TraceSpan:
        # [AI_SLOT_START: START_W3C_TRACEPARENT_SPAN]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Generate 16-byte (32-hex) `trace_id` and 8-byte (16-hex) `span_id` using `os.urandom`.
        # 2. Format W3C `traceparent = f"00-{trace_id}-{span_id}-01"` and store `TraceSpan`.
        trace_id = os.urandom(16).hex()
        span_id = os.urandom(8).hex()
        tp = f"00-{trace_id}-{span_id}-01"
        span = TraceSpan(
            trace_id=trace_id,
            span_id=span_id,
            traceparent=tp,
            operation=operation,
            started_at=time.perf_counter(),
        )
        self.spans[span_id] = span
        return span
        # [AI_SLOT_END: START_W3C_TRACEPARENT_SPAN]

    def end_span(self, span_id: str, success: bool = True) -> float:
        span = self.spans.get(span_id)
        dur = 0.0
        if span is not None:
            dur = round((time.perf_counter() - span.started_at) * 1000.0, 3)
            span.duration_ms = dur
            span.success = bool(success)
        # Single append path through record_outcome() to prevent double-recording latency samples
        self.record_outcome(success=success, duration_ms=dur)
        return dur

    def record_outcome(self, success: bool, duration_ms: float = 0.0) -> None:
        self.counters["requests_total"] = self.counters.get("requests_total", 0) + 1
        if not success:
            self.counters["requests_failed"] = self.counters.get("requests_failed", 0) + 1
        if duration_ms > 0.0:
            self.durations_ms.append(float(duration_ms))

    def get_error_rate(self) -> float:
        total = self.counters.get("requests_total", 0)
        if total <= 0:
            return 0.0
        return round(self.counters.get("requests_failed", 0) / total, 4)

    def render_prometheus_text(self) -> str:
        # [AI_SLOT_START: RENDER_PROMETHEUS_OPENMETRICS_TEXT]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Emit `# HELP` and `# TYPE` lines for `cortexa_requests_total`, `cortexa_requests_failed_total`, `cortexa_error_rate`, and `cortexa_request_duration_ms`.
        # 2. Return valid newline-terminated Prometheus text exposition format.
        total = self.counters.get("requests_total", 0)
        failed = self.counters.get("requests_failed", 0)
        err_rate = self.get_error_rate()
        dur_count = len(self.durations_ms)
        dur_sum = round(sum(self.durations_ms), 3)
        dur_max = round(max(self.durations_ms), 3) if self.durations_ms else 0.0
        lines = [
            "# HELP cortexa_requests_total Total number of crawl and extraction requests.",
            "# TYPE cortexa_requests_total counter",
            f"cortexa_requests_total {total}",
            "# HELP cortexa_requests_failed_total Total number of failed requests.",
            "# TYPE cortexa_requests_failed_total counter",
            f"cortexa_requests_failed_total {failed}",
            "# HELP cortexa_error_rate Ratio of failed requests to total requests.",
            "# TYPE cortexa_error_rate gauge",
            f"cortexa_error_rate {err_rate}",
            "# HELP cortexa_request_duration_ms Observed request duration in milliseconds.",
            "# TYPE cortexa_request_duration_ms summary",
            f"cortexa_request_duration_ms_sum {dur_sum}",
            f"cortexa_request_duration_ms_count {dur_count}",
            "# HELP cortexa_request_duration_ms_max Maximum observed request duration in milliseconds.",
            "# TYPE cortexa_request_duration_ms_max gauge",
            f"cortexa_request_duration_ms_max {dur_max}",
        ]
        return "\n".join(lines) + "\n"
        # [AI_SLOT_END: RENDER_PROMETHEUS_OPENMETRICS_TEXT]

