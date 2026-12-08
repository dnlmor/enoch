import asyncio

import pytest
from fastapi.testclient import TestClient

from app.api.routes.health import check_database, check_llm
from app.core.config import get_settings
from app.main import app


@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    ("database", "llm", "expected"),
    [("ok", "ok", "ok"), ("ok", "error", "degraded"), ("error", "ok", "degraded")],
)
def test_health_reports_dependency_status(client, database, llm, expected):
    app.dependency_overrides[check_database] = lambda: database
    app.dependency_overrides[check_llm] = lambda: llm

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == expected
    assert body["dependencies"] == {"database": database, "llm": llm}
    assert body["version"] == "0.1.0"


def test_database_check_reports_error_when_unreachable():
    assert check_database(get_settings()) == "error"


def test_llm_check_reports_error_when_unreachable():
    assert asyncio.run(check_llm(get_settings())) == "error"


def test_database_url_is_not_exposed_in_settings_repr():
    assert "test:test" not in repr(get_settings())
