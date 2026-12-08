"""Application settings, loaded from environment variables and backend/.env.

Settings are validated at startup: a missing or malformed value stops the app
with a clear error instead of failing later on the first request.
"""

from functools import lru_cache
from pathlib import Path
from uuid import UUID

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = Field(
        default=["http://127.0.0.1:5173", "http://localhost:5173"],
    )

    # SecretStr keeps the password out of logs, reprs and error messages.
    database_url: SecretStr

    # Version 1 is single-user: every document belongs to this fixed owner.
    # Version 1.5 replaces it with the authenticated (anonymous) user's ID.
    local_owner_id: UUID = UUID("00000000-0000-4000-8000-000000000001")

    upload_dir: Path = BACKEND_DIR / "storage" / "uploads"
    max_upload_mb: int = Field(default=20, gt=0, le=100)
    max_pdf_pages: int = Field(default=300, gt=0, le=2000)

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:4b-instruct"

    health_check_timeout_seconds: float = 3.0
    log_level: str = "INFO"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
