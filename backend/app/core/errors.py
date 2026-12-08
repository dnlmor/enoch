"""Application errors with stable codes and user-safe messages.

Every API error response has the same shape:
    {"error": {"code": "<stable_code>", "message": "<safe for users>"}}
Internal details (stack traces, SQL, paths) are logged, never returned.
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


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


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        body: dict[str, object] = {"code": exc.code, "message": exc.message}
        if exc.details:
            body["details"] = exc.details
        return JSONResponse(status_code=exc.status_code, content={"error": body})
