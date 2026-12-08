"""GET /health — reports whether the API and its dependencies are reachable.

The two checks are FastAPI dependencies so tests can replace them without a
database or a running Ollama.
"""

import logging
from typing import Annotated, Literal

import httpx2
import psycopg
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import __version__
from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])

DependencyStatus = Literal["ok", "error"]


class Dependencies(BaseModel):
    database: DependencyStatus
    llm: DependencyStatus


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    dependencies: Dependencies


def check_database(settings: Annotated[Settings, Depends(get_settings)]) -> DependencyStatus:
    try:
        with psycopg.connect(
            settings.database_url.get_secret_value(),
            connect_timeout=max(1, int(settings.health_check_timeout_seconds)),
        ) as conn:
            conn.execute("select 1")
        return "ok"
    except Exception as exc:  # noqa: BLE001 — any failure means "unavailable"
        # Log the error type only: messages can contain connection details.
        logger.warning("Database health check failed: %s", type(exc).__name__)
        return "error"


async def check_llm(settings: Annotated[Settings, Depends(get_settings)]) -> DependencyStatus:
    """Ollama is 'ok' only if it responds AND the configured model is pulled."""
    try:
        async with httpx2.AsyncClient(timeout=settings.health_check_timeout_seconds) as client:
            response = await client.get(f"{settings.ollama_base_url}/api/tags")
            response.raise_for_status()
        models = {m.get("name") for m in response.json().get("models", [])}
        if settings.ollama_model not in models:
            logger.warning("Ollama is running but model %s is not pulled", settings.ollama_model)
            return "error"
        return "ok"
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM health check failed: %s", type(exc).__name__)
        return "error"


@router.get("/health", response_model=HealthResponse)
def health(
    database: Annotated[DependencyStatus, Depends(check_database)],
    llm: Annotated[DependencyStatus, Depends(check_llm)],
) -> HealthResponse:
    status: Literal["ok", "degraded"] = "ok" if database == llm == "ok" else "degraded"
    return HealthResponse(
        status=status,
        version=__version__,
        dependencies=Dependencies(database=database, llm=llm),
    )
