"""Application settings, loaded from environment variables and backend/.env.

Settings are validated at startup: a missing or malformed value stops the app
with a clear error instead of failing later on the first request.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.generation.options import GenerationOptions
from app.ingestion.chunker import ChunkingConfig
from app.retrieval.reranker import resolve_reranker_name
from app.retrieval.settings import RetrievalSettings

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
    max_upload_mb: int = Field(default=50, gt=0, le=100)
    max_pdf_pages: int = Field(default=300, gt=0, le=2000)
    # Total size of all PDFs one owner may keep. Shown as the storage meter in the UI.
    max_library_mb: int = Field(default=50, gt=0, le=1000)

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_batch_size: int = Field(default=32, gt=0, le=256)
    # Load the model in the background at startup so the first question isn't slow.
    embedding_warmup: bool = True

    # Chunking, in embedding-model tokens (tuned in Milestone 7).
    chunk_target_tokens: int = Field(default=350, gt=0)
    chunk_overlap_tokens: int = Field(default=60, ge=0)
    chunk_max_tokens: int = Field(default=510, gt=0, le=510)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3.5:9b"
    ollama_temperature: float = Field(default=0.1, ge=0, le=2)
    # 8192 since 8c: room for up to 10 passages (broad and multi-document questions);
    # a lookup still gets 5, so its prompt is unchanged.
    ollama_num_ctx: int = Field(default=8192, ge=1024, le=131072)
    ollama_num_predict: int = Field(default=512, ge=32, le=4096)
    ollama_timeout_seconds: float = Field(default=120, gt=0, le=600)
    # qwen3.5 thinks by default: false turns it off (decided 2026-12-17: thinking off
    # unless the 9B falls short). For a model without thinking, such as the earlier
    # qwen3:4b-instruct, set OLLAMA_THINK=null so nothing is sent.
    ollama_think: bool | None = False
    # Judgement questions in two steps (facts listed, checked, then judged). Off since
    # 2026-12-18: on qwen3.5:9b step A gave a usable table for 4 of 10 judgement items
    # (none for the MVP question) and added 8-19 s; kept for weaker models (V1.5).
    judgement_two_step: bool = False
    # Superlative check ("the most", "the lowest", "the fastest"): the value the answer
    # names is compared with the others in the cited passage; one retry when it is
    # wrong. On since 2026-12-23 (jd-/ob- items: 1 retry, which fixed jd-08; no false
    # alarms in 341 recorded answers).
    verdict_check: bool = True
    # Brainstorm answers as idea cards (facts / reasoning / assumptions / what to check).
    # On since 2026-12-23: 5/5 brainstorm items as cards, writing time as without cards.
    idea_cards: bool = True
    # Slide pictures (9b-2): described by the model at upload, labelled as model-written.
    # Only pictures shown at least PICTURE_MIN_SHARE of the slide's width and height
    # (icons and logos are skipped), at most PICTURE_MAX_PER_DOCUMENT per presentation.
    picture_descriptions: bool = True
    picture_max_per_document: int = Field(default=20, ge=0, le=100)
    picture_min_share: float = Field(default=0.15, gt=0, le=1)
    # Log raw model output when an answer is withheld (development aid; it can
    # quote document text, so keep it off for any shared or public deployment).
    log_withheld_model_output: bool = True

    # Retrieval (tuned in Milestone 7).
    retrieval_top_k: int = Field(default=5, ge=1, le=20)
    # Fetch more candidates than top_k so overlap removal can refill the list.
    retrieval_candidate_multiplier: int = Field(default=4, ge=1, le=20)
    # Same-document chunks sharing at least this share of their word sequences are redundant.
    retrieval_overlap_threshold: float = Field(default=0.5, gt=0, le=1)
    # Optional cut-off: drop results with a larger cosine distance (lower = closer).
    retrieval_max_distance: float | None = Field(default=None, gt=0, le=2)
    max_documents_per_query: int = Field(default=50, ge=1, le=500)
    # Combine vector search with keyword (full-text) search.
    retrieval_hybrid: bool = True
    # Cross-encoder reranker (Milestone 10): "" = off, "minilm", "bge", or a Hugging Face
    # model id. Re-scores the best RETRIEVAL_RERANK_CANDIDATES merged candidates.
    reranker_model: str = ""
    retrieval_rerank_candidates: int = Field(default=20, ge=1, le=100)
    # Small-to-big context (Milestone 10): add this many chunks on each side of the best
    # CONTEXT_NEIGHBOUR_PASSAGES passages, within the context budget. 0 = off.
    context_neighbours: int = Field(default=0, ge=0, le=2)
    context_neighbour_passages: int = Field(default=2, ge=1, le=10)
    # Corrective search (Milestone 10): one more search and answer after a partial answer
    # ("partial", the default since the 2026-12-21 runs), also after a refusal ("all"),
    # or never ("off"). true/false are read as all/off.
    corrective_search: Literal["off", "partial", "all"] = "partial"

    @field_validator("corrective_search", mode="before")
    @classmethod
    def _corrective_from_bool(cls, value):
        if isinstance(value, bool):
            return "all" if value else "off"
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return "all" if value.strip().lower() == "true" else "off"
        return value

    # Put the question before the sources as well as after them in the prompt.
    prompt_question_first: bool = True
    # Follow-up questions: "context" (previous question helps the search, last turns in
    # the prompt) or "rewrite" (extra model call). Context won on the 7d benchmark:
    # 8/8 vs 4/8 correct outcomes, about 1 s faster; rewriting copied facts from earlier
    # answers into the question.
    followup_mode: Literal["rewrite", "context"] = "context"
    # Earlier turns of a conversation used for a follow-up.
    history_turns: int = Field(default=3, ge=0, le=10)
    enable_debug_endpoints: bool = True

    health_check_timeout_seconds: float = 3.0
    log_level: str = "INFO"
    # "json" for one JSON object per line (log collectors), "text" for reading.
    log_format: Literal["text", "json"] = "text"

    # Rate limits per user (in memory, per process). Model calls are questions and
    # summaries; each takes several seconds of the model's time.
    rate_limit_enabled: bool = True
    rate_limit_model_calls_per_minute: int = Field(default=20, ge=1, le=1000)
    rate_limit_uploads_per_hour: int = Field(default=30, ge=1, le=10000)

    @property
    def chunking(self) -> ChunkingConfig:
        return ChunkingConfig(
            target_tokens=self.chunk_target_tokens,
            overlap_tokens=self.chunk_overlap_tokens,
            max_tokens=self.chunk_max_tokens,
        )

    @field_validator("ollama_think", mode="before")
    @classmethod
    def _think_unset(cls, value):
        # OLLAMA_THINK=null (or none, default, empty): send nothing, for models
        # without thinking such as qwen3:4b-instruct.
        if isinstance(value, str) and value.strip().lower() in ("", "null", "none", "default"):
            return None
        return value

    @model_validator(mode="after")
    def _check_chunking(self) -> Settings:
        self.chunking  # raises ValueError on an inconsistent combination  # noqa: B018
        return self

    @model_validator(mode="after")
    def _check_production(self) -> Settings:
        """A production deployment must not run with development aids switched on."""
        if self.app_env != "production":
            return self
        problems = []
        if self.log_withheld_model_output:
            problems.append("LOG_WITHHELD_MODEL_OUTPUT must be false (it logs document text)")
        if self.enable_debug_endpoints:
            problems.append("ENABLE_DEBUG_ENDPOINTS must be false (/search, /metrics)")
        if not self.rate_limit_enabled:
            problems.append("RATE_LIMIT_ENABLED must be true")
        if problems:
            raise ValueError("Unsafe production settings: " + "; ".join(problems))
        return self

    @property
    def retrieval(self) -> RetrievalSettings:
        return RetrievalSettings(
            top_k=self.retrieval_top_k,
            candidate_multiplier=self.retrieval_candidate_multiplier,
            overlap_threshold=self.retrieval_overlap_threshold,
            max_distance=self.retrieval_max_distance,
            max_documents=self.max_documents_per_query,
            hybrid=self.retrieval_hybrid,
            rerank_candidates=self.retrieval_rerank_candidates,
            neighbours=self.context_neighbours,
            neighbour_passages=self.context_neighbour_passages,
            corrective=self.corrective_search,
        )

    @property
    def reranker_name(self) -> str:
        """The Hugging Face id of the reranker, or "" when reranking is off."""
        return resolve_reranker_name(self.reranker_model)

    @property
    def generation(self) -> GenerationOptions:
        return GenerationOptions(
            temperature=self.ollama_temperature,
            num_ctx=self.ollama_num_ctx,
            num_predict=self.ollama_num_predict,
            think=self.ollama_think,
            judgement_two_step=self.judgement_two_step,
            verdict_check=self.verdict_check,
            idea_cards=self.idea_cards,
            question_first=self.prompt_question_first,
        )

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def max_library_bytes(self) -> int:
        return self.max_library_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
