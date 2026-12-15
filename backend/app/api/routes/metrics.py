"""Debug endpoint: timings and counters of this process (only with debug endpoints on)."""

from fastapi import APIRouter

from app.core.metrics import metrics

router = APIRouter(tags=["debug"])


@router.get("/metrics")
def get_metrics() -> dict[str, object]:
    """p50/p90/p99/max of recent timings (ms) per route and per answer stage, and counters
    (answer outcomes, withheld reasons, retries, rate-limited requests, HTTP status classes).
    In memory only: resets when the server restarts."""
    return metrics.snapshot()
