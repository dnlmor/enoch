import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api.routes import documents, health
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.db.documents import PostgresDocumentRepository
from app.db.pool import create_pool
from app.ingestion.embedder import SentenceTransformerEmbedder
from app.storage.local import LocalFileStorage

logger = logging.getLogger(__name__)

# Multipart framing adds some bytes on top of the file itself.
_MULTIPART_OVERHEAD_BYTES = 64 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    pool = create_pool(settings)
    pool.open(wait=False)
    app.state.db_pool = pool
    app.state.storage = LocalFileStorage(settings.upload_dir)
    # Loads lazily on the first document, so startup stays fast.
    app.state.embedder = SentenceTransformerEmbedder(
        settings.embedding_model, batch_size=settings.embedding_batch_size
    )
    try:
        interrupted = PostgresDocumentRepository(pool).fail_interrupted()
        if interrupted:
            logger.warning("Marked %d interrupted document(s) as failed", interrupted)
    except Exception as exc:  # noqa: BLE001 — the API still starts; /health shows the DB state
        logger.warning("Startup recovery skipped: %s", type(exc).__name__)
    try:
        yield
    finally:
        pool.close()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(title="Enoch API", version=__version__, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["*"],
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
                        "error": {
                            "code": "file_too_large",
                            "message": "The file is larger than the upload limit.",
                            "details": {"max_mb": settings.max_upload_mb},
                        }
                    },
                )
        return await call_next(request)

    register_error_handlers(app)
    app.include_router(health.router, prefix=settings.api_prefix)
    app.include_router(documents.router, prefix=settings.api_prefix)
    return app


app = create_app()
