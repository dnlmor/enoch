import logging
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api.dependencies import build_limiters
from app.api.routes import chat, conversations, documents, health, metrics, search
from app.core.config import get_settings
from app.core.errors import error_body, register_error_handlers
from app.core.logging import configure_logging
from app.core.metrics import metrics as app_metrics
from app.core.request_context import new_request_id, set_request_id
from app.db.documents import PostgresDocumentRepository
from app.db.pool import create_pool
from app.generation.llm_client import OllamaClient
from app.ingestion.embedder import SentenceTransformerEmbedder
from app.retrieval.reranker import CrossEncoderReranker, Reranker
from app.storage.local import LocalFileStorage

logger = logging.getLogger(__name__)

# Multipart framing adds some bytes on top of the file itself.
_MULTIPART_OVERHEAD_BYTES = 64 * 1024


def _warm_up(embedder: SentenceTransformerEmbedder, reranker: Reranker | None) -> None:
    try:
        embedder.warm_up()
    except Exception as exc:  # noqa: BLE001 — warm-up is an optimisation, never fatal
        logger.warning("Embedding warm-up failed: %s", type(exc).__name__)
    if reranker is not None:
        try:
            reranker.warm_up()
        except Exception as exc:  # noqa: BLE001 — never fatal; the first question loads it
            logger.warning("Reranker warm-up failed: %s", type(exc).__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    pool = create_pool(settings)
    pool.open(wait=False)
    app.state.db_pool = pool
    app.state.storage = LocalFileStorage(settings.upload_dir)
    # Loads lazily on the first document, so startup stays fast.
    embedder = SentenceTransformerEmbedder(
        settings.embedding_model, batch_size=settings.embedding_batch_size
    )
    app.state.embedder = embedder
    reranker = CrossEncoderReranker(settings.reranker_name) if settings.reranker_name else None
    app.state.reranker = reranker
    llm = OllamaClient(
        settings.ollama_base_url,
        settings.ollama_model,
        timeout_seconds=settings.ollama_timeout_seconds,
    )
    app.state.llm = llm
    if settings.embedding_warmup:
        # Background thread: the API accepts requests immediately; a question
        # that arrives during warm-up simply waits for the same model load.
        threading.Thread(target=_warm_up, args=(embedder, reranker), daemon=True).start()
    try:
        interrupted = PostgresDocumentRepository(pool).fail_interrupted()
        if interrupted:
            logger.warning("Marked %d interrupted document(s) as failed", interrupted)
    except Exception as exc:  # noqa: BLE001 — the API still starts; /health shows the DB state
        logger.warning("Startup recovery skipped: %s", type(exc).__name__)
    try:
        yield
    finally:
        llm.close()
        pool.close()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)

    app = FastAPI(title="Enoch API", version=__version__, lifespan=lifespan)
    app.state.limiters = build_limiters(settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )

    upload_path = f"{settings.api_prefix}/documents"

    @app.middleware("http")
    async def reject_oversized_uploads(request: Request, call_next):  # type: ignore[no-untyped-def]
        # Refuse before the body is read or spooled to disk, when the client
        # declares its size. Chunked uploads are still capped by the route.
        if request.method == "POST" and request.url.path == upload_path:
            declared = request.headers.get("content-length")
            limit = settings.max_upload_bytes + _MULTIPART_OVERHEAD_BYTES
            if declared and declared.isdigit() and int(declared) > limit:
                return JSONResponse(
                    status_code=413,
                    content={
                        "error": error_body(
                            "file_too_large",
                            "The file is larger than the upload limit.",
                            {"max_mb": settings.max_upload_mb},
                        )
                    },
                )
        return await call_next(request)

    # Added last, so it runs first: every request (even a refused upload) gets an ID,
    # an access log line and a timing.
    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = new_request_id()
        set_request_id(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            app_metrics.count("http.5xx")
            raise  # the 500 handler logs it and answers with the request ID
        elapsed_ms = (time.perf_counter() - started) * 1000
        # The route template ("/documents/{document_id}"), not the raw path.
        route = request.scope.get("route")
        path = getattr(route, "path", "unmatched")
        app_metrics.observe(f"http {request.method} {path}", elapsed_ms)
        app_metrics.count(f"http.{response.status_code // 100}xx")
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "%s %s %d %.0f ms",
            request.method,
            path,
            response.status_code,
            elapsed_ms,
            extra={
                "fields": {
                    "method": request.method,
                    "route": path,
                    "status": response.status_code,
                    "duration_ms": round(elapsed_ms, 1),
                }
            },
        )
        return response

    register_error_handlers(app)
    app.include_router(health.router, prefix=settings.api_prefix)
    app.include_router(documents.router, prefix=settings.api_prefix)
    app.include_router(chat.router, prefix=settings.api_prefix)
    app.include_router(conversations.router, prefix=settings.api_prefix)
    if settings.enable_debug_endpoints:
        app.include_router(search.router, prefix=settings.api_prefix)
        app.include_router(metrics.router, prefix=settings.api_prefix)
    return app


app = create_app()
