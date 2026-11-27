"""ASGI middlewares: request context and logging, request body size limit."""

import logging
import time
import uuid
from collections.abc import Callable

from fastapi import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import request_id_var

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"
_MAX_CLIENT_REQUEST_ID_LENGTH = 128


class RequestContextMiddleware:
    """Assigns a request id, echoes it in `X-Request-ID` and logs each request.

    A client-provided `X-Request-ID` is reused so logs can be correlated end to end.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _client_request_id(scope) or uuid.uuid4().hex
        token = request_id_var.set(request_id)
        start = time.perf_counter()
        status_code = 500

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = list(message.get("headers", []))
                headers.append((REQUEST_ID_HEADER.lower().encode(), request_id.encode()))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            logger.info(
                "request completed",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status_code": status_code,
                    "duration_ms": round((time.perf_counter() - start) * 1000, 1),
                },
            )
            request_id_var.reset(token)


def _client_request_id(scope: Scope) -> str | None:
    headers: list[tuple[bytes, bytes]] = scope["headers"]
    for name, value in headers:
        if name == REQUEST_ID_HEADER.lower().encode():
            candidate = value.decode("latin-1").strip()
            if 0 < len(candidate) <= _MAX_CLIENT_REQUEST_ID_LENGTH and candidate.isprintable():
                return candidate
    return None


class BodySizeLimitMiddleware:
    """Rejects request bodies larger than `max_bytes` with 413.

    Requests announcing a larger `Content-Length` are refused before anything is read.
    Bodies sent without a length (chunked) are counted while they stream in.

    Together with the multipart spool size set in `app.main`, this guarantees an
    uploaded CV is held in memory only and never spills to a temporary file.
    """

    def __init__(
        self, app: ASGIApp, max_bytes: int, too_large_response: Callable[[], ASGIApp]
    ) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.too_large_response = too_large_response

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared_length = _content_length(scope)
        if declared_length is not None and declared_length > self.max_bytes:
            await self.too_large_response()(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    # FastAPI re-raises HTTPException from body parsing unchanged, so this
                    # reaches the app's exception handlers and becomes a 413 response.
                    raise HTTPException(status_code=413)
            return message

        await self.app(scope, limited_receive, send)


def _content_length(scope: Scope) -> int | None:
    for name, value in scope["headers"]:
        if name == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None
