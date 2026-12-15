"""In-memory timing metrics and counters for this process.

Each timing keeps its most recent values (a bounded window) for percentiles, plus a
running count. Nothing leaves the process; GET /metrics shows a snapshot when debug
endpoints are on. Values reset when the server restarts.
"""

import math
import threading
from collections import Counter, deque


class Metrics:
    def __init__(self, window: int = 500) -> None:
        self._window = window
        self._lock = threading.Lock()
        self._timings: dict[str, deque[float]] = {}
        self._timing_counts: Counter[str] = Counter()
        self._counts: Counter[str] = Counter()

    def observe(self, name: str, milliseconds: float) -> None:
        with self._lock:
            values = self._timings.setdefault(name, deque(maxlen=self._window))
            values.append(float(milliseconds))
            self._timing_counts[name] += 1

    def count(self, name: str, amount: int = 1) -> None:
        with self._lock:
            self._counts[name] += amount

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            timings = {
                name: {
                    "count": self._timing_counts[name],
                    "p50": _percentile(values, 50),
                    "p90": _percentile(values, 90),
                    "p99": _percentile(values, 99),
                    "max": round(max(values), 1),
                }
                for name, values in sorted(self._timings.items())
                if values
            }
            return {
                "window": self._window,
                "timings_ms": timings,
                "counts": dict(sorted(self._counts.items())),
            }

    def reset(self) -> None:
        with self._lock:
            self._timings.clear()
            self._timing_counts.clear()
            self._counts.clear()


def _percentile(values: deque[float], percent: int) -> float:
    """Nearest-rank percentile of the recent values."""
    ordered = sorted(values)
    rank = max(1, math.ceil(percent / 100 * len(ordered)))
    return round(ordered[rank - 1], 1)


metrics = Metrics()
