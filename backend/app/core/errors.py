"""Application errors with stable codes and user-safe messages.

Every API error response has the same shape:
    {"error": {"code": "<stable_code>", "message": "<safe for users>"}}
Internal details (stack traces, SQL, paths) are logged, never returned.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


class AppError(Exception):
    status_code = 400
    code = "bad_request"
    message = "The request could not be processed."

    def __init__(self, message: str | None = None, **details: object) -> None:
        super().__init__(message or self.message)
        self.message = message or self.message
        self.details = details


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"
    message = "The requested resource was not found."


class FileTooLargeError(AppError):
    status_code = 413
    code = "file_too_large"
    message = "The file is larger than the upload limit."


class UnsupportedFileTypeError(AppError):
    status_code = 415
    code = "unsupported_file_type"
    message = "Only PDF files are supported."


class InvalidPdfError(AppError):
    status_code = 422
    code = "invalid_pdf"
    message = "The file could not be opened as a PDF. It may be damaged or password-protected."


class TooManyPagesError(AppError):
    status_code = 422
    code = "too_many_pages"
    message = "The PDF has more pages than the limit."


class DuplicateDocumentError(AppError):
    status_code = 409
    code = "duplicate_document"
    message = "This file has already been uploaded."


class LibraryFullError(AppError):
    status_code = 409
    code = "library_full"
    message = "Your library is full. Delete a document to make room."

    def __init__(self, *, used_bytes: int, file_bytes: int, limit_bytes: int) -> None:
        mb = 1024 * 1024
        super().__init__(
            f"Your library is full: {used_bytes / mb:.1f} MB of {limit_bytes // mb} MB is used "
            f"and this file is {file_bytes / mb:.1f} MB. Delete a document to make room.",
            used_bytes=used_bytes,
            file_bytes=file_bytes,
            limit_bytes=limit_bytes,
        )


class SummaryNotVerifiedError(AppError):
    status_code = 422
    code = "summary_not_verified"
    message = "Enoch could not write a summary it could verify against the document. Try again."


class NoDocumentsSelectedError(AppError):
    status_code = 422
    code = "no_documents_selected"
    message = "Select at least one document to search."


class DocumentNotReadyError(AppError):
    status_code = 409
    code = "document_not_ready"
    message = "Some selected documents are still processing or failed to process."


class StorageDeletionError(AppError):
    status_code = 503
    code = "storage_unavailable"
    message = "The file could not be deleted right now. Nothing was removed; please try again."


class LLMUnavailableAPIError(AppError):
    status_code = 503
    code = "llm_unavailable"
    message = "The language model is not available. Is Ollama running?"


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Same envelope as every other error; field locations help the frontend.
        fields = [
            {"field": ".".join(str(p) for p in e["loc"][1:]), "problem": e["msg"]}
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Some fields in the request are invalid.",
                    "details": {"fields": fields},
                }
            },
        )

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        body: dict[str, object] = {"code": exc.code, "message": exc.message}
        if exc.details:
            body["details"] = exc.details
        return JSONResponse(status_code=exc.status_code, content={"error": body})
