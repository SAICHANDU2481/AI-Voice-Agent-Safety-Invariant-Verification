"""Real-time runtime metrics collector for RPS, latency percentiles, errors, and worker utilization."""

from collections import deque
from dataclasses import dataclass
import math
import threading
import time


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 3)
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(sorted_vals[int(k)], 3)
    return round(sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f), 3)


@dataclass
class MetricsSnapshot:
    rps: float
    error_rate: float
    total_requests: int
    total_errors: int
    api_p50_ms: float
    api_p95_ms: float
    api_p99_ms: float
    eval_avg_ms: float
    eval_p50_ms: float
    eval_p95_ms: float
    eval_p99_ms: float


class RuntimeMetricsCollector:
    """Thread-safe sliding window collector backed by actual request and worker timings."""

    def __init__(self, window_seconds: int = 60, max_samples: int = 10000):
        self._lock = threading.Lock()
        self._window_seconds = window_seconds
        self._request_timestamps: deque[float] = deque()
        self._error_timestamps: deque[float] = deque()
        self._api_latencies: deque[float] = deque(maxlen=max_samples)
        self._eval_latencies: deque[float] = deque(maxlen=max_samples)
        self._total_requests = 0
        self._total_errors = 0

    def _prune(self, now: float) -> None:
        cutoff = now - self._window_seconds
        while self._request_timestamps and self._request_timestamps[0] < cutoff:
            self._request_timestamps.popleft()
        while self._error_timestamps and self._error_timestamps[0] < cutoff:
            self._error_timestamps.popleft()

    def record_api_request(self, latency_ms: float, is_error: bool = False) -> None:
        now = time.monotonic()
        with self._lock:
            self._total_requests += 1
            self._request_timestamps.append(now)
            self._api_latencies.append(latency_ms)
            if is_error:
                self._total_errors += 1
                self._error_timestamps.append(now)
            self._prune(now)

    def record_evaluation_latency(self, latency_ms: float) -> None:
        with self._lock:
            self._eval_latencies.append(latency_ms)

    def snapshot(self) -> MetricsSnapshot:
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            req_in_window = len(self._request_timestamps)
            err_in_window = len(self._error_timestamps)
            rps = round(req_in_window / max(1, min(self._window_seconds, 10 if req_in_window > 0 else self._window_seconds)), 2)
            # More accurate RPS over actual span of timestamps in window
            if req_in_window >= 2:
                span = max(1.0, now - self._request_timestamps[0])
                rps = round(req_in_window / span, 2)
            elif req_in_window == 1:
                rps = 1.0

            error_rate = round((err_in_window / req_in_window) * 100.0, 2) if req_in_window else 0.0
            api_sorted = sorted(self._api_latencies)
            eval_sorted = sorted(self._eval_latencies)
            eval_avg = round(sum(eval_sorted) / len(eval_sorted), 3) if eval_sorted else 0.0

            return MetricsSnapshot(
                rps=rps,
                error_rate=error_rate,
                total_requests=self._total_requests,
                total_errors=self._total_errors,
                api_p50_ms=_percentile(api_sorted, 50),
                api_p95_ms=_percentile(api_sorted, 95),
                api_p99_ms=_percentile(api_sorted, 99),
                eval_avg_ms=eval_avg,
                eval_p50_ms=_percentile(eval_sorted, 50),
                eval_p95_ms=_percentile(eval_sorted, 95),
                eval_p99_ms=_percentile(eval_sorted, 99),
            )


metrics_collector = RuntimeMetricsCollector()
