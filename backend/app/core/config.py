"""Application settings, loaded from environment variables and backend/.env.

Settings are validated at startup: a missing or malformed value stops the app
with a clear error instead of failing later on the first request.
"""

from functools import lru_cache
from pathlib import Path
from uuid import UUID

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.ingestion.chunker import ChunkingConfig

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
    embedding_batch_size: int = Field(default=32, gt=0, le=256)

    # Chunking, in embedding-model tokens (tuned in Milestone 7).
    chunk_target_tokens: int = Field(default=350, gt=0)
    chunk_overlap_tokens: int = Field(default=60, ge=0)
    chunk_max_tokens: int = Field(default=510, gt=0, le=510)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:4b-instruct"

    health_check_timeout_seconds: float = 3.0
    log_level: str = "INFO"

    @property
    def chunking(self) -> ChunkingConfig:
        return ChunkingConfig(
            target_tokens=self.chunk_target_tokens,
            overlap_tokens=self.chunk_overlap_tokens,
            max_tokens=self.chunk_max_tokens,
        )

    @model_validator(mode="after")
    def _check_chunking(self) -> Settings:
        self.chunking  # raises ValueError on an inconsistent combination  # noqa: B018
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
