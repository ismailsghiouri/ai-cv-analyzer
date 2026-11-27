"""API errors: every failure is answered with an `ErrorResponse` carrying a French message."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import get_settings
from app.models.error import ErrorResponse
from app.services.document_parser import (
    DocumentParsingError,
    EmptyDocumentError,
    FileTooLargeError,
    UnreadableDocumentError,
    UnsupportedFormatError,
)

logger = logging.getLogger(__name__)


class APIError(Exception):
    """An error raised by a route, answered as-is with an `ErrorResponse`."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def error_response(
    status_code: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    """Build the JSON response for an error."""
    content = ErrorResponse(code=code, message=message).model_dump()
    return JSONResponse(status_code=status_code, content=content, headers=headers)


def file_too_large_message() -> str:
    return (
        f"Le fichier dépasse la taille maximale autorisée ({get_settings().max_upload_size_mb} Mo)."
    )


def payload_too_large_response() -> JSONResponse:
    """413 answer for a request body over the size limit."""
    return error_response(413, FileTooLargeError.code, file_too_large_message())


def _document_error_status_and_message(exc: DocumentParsingError) -> tuple[int, str]:
    if isinstance(exc, FileTooLargeError):
        return 413, file_too_large_message()
    if isinstance(exc, UnsupportedFormatError):
        return 415, "Format de fichier non pris en charge. Envoyez un CV au format PDF ou DOCX."
    if isinstance(exc, EmptyDocumentError):
        return 422, (
            "Aucun texte n'a pu être extrait du CV. "
            "S'il s'agit d'un document scanné, exportez-le en PDF texte."
        )
    if isinstance(exc, UnreadableDocumentError):
        return (
            422,
            "Le fichier est illisible : il est peut-être corrompu ou protégé par un mot de passe.",
        )
    return 422, "Le CV n'a pas pu être lu."


_FIELD_MESSAGES = {
    "cv_file": "Veuillez joindre votre CV (PDF ou DOCX).",
    "job_offer": "Veuillez coller le texte de l'offre d'emploi.",
}


def _validation_message(exc: RequestValidationError) -> str:
    for error in exc.errors():
        field = error.get("loc", ())[-1:]
        if field and field[0] in _FIELD_MESSAGES:
            return _FIELD_MESSAGES[field[0]]
    return "La requête est invalide."


_HTTP_MESSAGES = {
    404: ("not_found", "Ressource introuvable."),
    405: ("method_not_allowed", "Méthode non autorisée."),
}


def register_exception_handlers(app: FastAPI) -> None:
    """Answer every error with an `ErrorResponse`."""

    @app.exception_handler(APIError)
    async def _api_error(_: Request, exc: APIError) -> JSONResponse:
        return error_response(exc.status_code, exc.code, exc.message)

    @app.exception_handler(DocumentParsingError)
    async def _document_error(_: Request, exc: DocumentParsingError) -> JSONResponse:
        status_code, message = _document_error_status_and_message(exc)
        logger.info("cv rejected", extra={"error_code": exc.code, "reason": str(exc)})
        return error_response(status_code, exc.code, message)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [".".join(str(part) for part in error.get("loc", ())) for error in exc.errors()]
        logger.info("invalid request", extra={"error_code": "invalid_request", "fields": fields})
        return error_response(422, "invalid_request", _validation_message(exc))

    @app.exception_handler(RateLimitExceeded)
    async def _rate_limited(_: Request, exc: RateLimitExceeded) -> JSONResponse:
        logger.warning("rate limit exceeded", extra={"limit": exc.detail})
        retry_after = str(exc.limit.limit.get_expiry()) if exc.limit is not None else "60"
        return error_response(
            429,
            "rate_limited",
            "Trop de requêtes. Veuillez patienter une minute avant de relancer une analyse.",
            headers={"Retry-After": retry_after},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 413:
            return payload_too_large_response()
        code, message = _HTTP_MESSAGES.get(
            exc.status_code, ("http_error", "La requête n'a pas pu être traitée.")
        )
        return error_response(exc.status_code, code, message)

    @app.exception_handler(Exception)
    async def _unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error")
        return error_response(
            500, "internal_error", "Une erreur inattendue est survenue. Veuillez réessayer."
        )
