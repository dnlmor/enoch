"""Request IDs, structured logs, metrics, rate limits and production settings (7e)."""

import json
import logging
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.dependencies import get_document_repository
from app.core.config import Settings
from app.core.logging import JsonFormatter
from app.core.metrics import Metrics, metrics
from app.core.rate_limit import SlidingWindowLimiter
from app.core.request_context import set_request_id
from app.main import app
from tests.fakes import InMemoryDocumentRepository


@pytest.fixture
def client():
    repo = InMemoryDocumentRepository()
    app.dependency_overrides[get_document_repository] = lambda: repo
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def test_every_response_has_a_request_id_and_errors_repeat_it(client):
    response = client.get(f"/api/v1/documents/{uuid4()}")
    assert response.status_code == 404
    request_id = response.headers["X-Request-ID"]
    assert len(request_id) == 16
    assert response.json()["error"]["request_id"] == request_id
    other = client.get("/api/v1/documents").headers["X-Request-ID"]
    assert other != request_id


def test_log_lines_carry_the_request_id(client, caplog):
    with caplog.at_level(logging.INFO, logger="app.main"):
        response = client.get("/api/v1/documents")
    (line,) = [r for r in caplog.records if r.name == "app.main"]
    assert line.request_id == response.headers["X-Request-ID"]
    assert line.fields == {
        "method": "GET",
        "route": "/documents",
        "status": 200,
        "duration_ms": line.fields["duration_ms"],
    }


def test_unexpected_errors_get_the_standard_envelope_without_internals(client):
    class Broken(InMemoryDocumentRepository):
        def list(self, owner_id):
            raise RuntimeError("password=hunter2 in a stack trace")

    app.dependency_overrides[get_document_repository] = lambda: Broken()
    response = client.get("/api/v1/documents")
    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "internal_error"
    assert "hunter2" not in response.text
    assert error["request_id"]


def test_json_log_format():
    set_request_id("abc123")
    record = logging.getLogger("x").makeRecord(
        "x",
        logging.INFO,
        "f.py",
        1,
        "Answer: %s",
        ("answered",),
        None,
        extra={"fields": {"outcome": "answered"}},
    )
    entry = json.loads(JsonFormatter().format(record))
    assert entry["message"] == "Answer: answered"
    assert entry["request_id"] == "abc123"
    assert entry["outcome"] == "answered"
    set_request_id(None)


def test_metrics_endpoint_reports_route_timings_and_status_classes(client):
    client.get("/api/v1/documents")
    client.get(f"/api/v1/documents/{uuid4()}")
    snapshot = client.get("/api/v1/metrics").json()
    timing = snapshot["timings_ms"]["http GET /documents"]
    assert timing["count"] == 1 and timing["p50"] >= 0
    assert snapshot["counts"]["http.2xx"] >= 1 and snapshot["counts"]["http.4xx"] == 1


def test_percentiles():
    m = Metrics(window=100)
    for value in range(1, 101):
        m.observe("x", value)
    t = m.snapshot()["timings_ms"]["x"]
    assert (t["p50"], t["p90"], t["p99"], t["max"], t["count"]) == (50, 90, 99, 100, 100)


def test_sliding_window_limiter():
    now = [0.0]
    limiter = SlidingWindowLimiter(2, 60, clock=lambda: now[0])
    assert limiter.hit("a") is None and limiter.hit("a") is None
    assert limiter.hit("a") == 60
    assert limiter.hit("b") is None  # per user
    now[0] = 30
    assert limiter.hit("a") == 30
    now[0] = 60.01
    assert limiter.hit("a") is None


def test_model_calls_are_rate_limited_with_retry_after(client):
    app.state.limiters["model_calls"] = SlidingWindowLimiter(1, 60)
    body = {"question": "Anything?", "document_ids": [str(uuid4())]}
    client.post("/api/v1/chat", json=body)  # counted (404: unknown document)
    response = client.post("/api/v1/chat", json=body)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"
    error = response.json()["error"]
    assert error["code"] == "rate_limited" and error["details"] == {"retry_after_seconds": 60}
    assert metrics.snapshot()["counts"]["rate_limited.model_calls"] == 1


def test_production_refuses_development_settings():
    with pytest.raises(ValidationError, match="LOG_WITHHELD_MODEL_OUTPUT"):
        Settings(app_env="production", database_url="postgresql://x")  # type: ignore[call-arg]
    safe = Settings(  # type: ignore[call-arg]
        app_env="production",
        database_url="postgresql://x",
        log_withheld_model_output=False,
        enable_debug_endpoints=False,
    )
    assert safe.rate_limit_enabled
