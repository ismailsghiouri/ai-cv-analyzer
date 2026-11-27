"""FastAPI application entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.formparsers import MultiPartParser

from app.api.analyze import router as analyze_router
from app.api.errors import payload_too_large_response, register_exception_handlers
from app.api.health import router as health_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.middleware import REQUEST_ID_HEADER, BodySizeLimitMiddleware, RequestContextMiddleware
from app.core.rate_limit import limiter
from app.services.analysis_pipeline import get_analysis_pipeline


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Load NLP resources once at startup rather than on the first request."""
    get_analysis_pipeline()
    yield


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()
    configure_logging(settings.log_level)

    # Starlette spools uploads to a temporary file above `spool_max_size` (1 MB by
    # default). Raising it to the largest accepted body keeps every CV in memory;
    # `BodySizeLimitMiddleware` rejects anything bigger before it is buffered.
    MultiPartParser.spool_max_size = settings.max_request_size_bytes

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Analyze a CV against a job offer: skills, match score and LLM advice.",
        lifespan=lifespan,
    )
    app.state.limiter = limiter
    register_exception_handlers(app)

    # Middlewares added last run first: CORS is outermost so that error responses
    # produced by the inner middlewares carry CORS headers too.
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_bytes=settings.max_request_size_bytes,
        too_large_response=payload_too_large_response,
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER, "Retry-After"],
    )

    app.include_router(health_router)
    app.include_router(analyze_router)
    return app


app = create_app()
