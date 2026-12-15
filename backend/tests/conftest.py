import os

# Real-service tests (make test-llm) need the real Ollama address: remember it
# before the overrides below point every other test at a closed port.
os.environ.setdefault(
    "ENOCH_REAL_OLLAMA_BASE_URL", os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
)

# Tests never read backend/.env or touch the real database.
# Port 1 on localhost refuses connections immediately.
os.environ["DATABASE_URL"] = "postgresql://test:test@127.0.0.1:1/test"
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:1"
os.environ["HEALTH_CHECK_TIMEOUT_SECONDS"] = "1"

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_limits_and_metrics():
    """Rate limits and metrics live in the app process: start every test from zero."""
    from app.api.dependencies import build_limiters  # noqa: PLC0415
    from app.core.config import get_settings  # noqa: PLC0415
    from app.core.metrics import metrics  # noqa: PLC0415
    from app.main import app  # noqa: PLC0415

    app.state.limiters = build_limiters(get_settings())
    metrics.reset()
    yield
