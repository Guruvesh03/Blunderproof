"""FastAPI application entrypoint."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.analysis.queue import get_analysis_worker
from app.api import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import InMemoryRateLimiter, verify_bearer_token
from app.db.session import get_engine, get_session_factory
from app.engine.stockfish import (
    StockfishError,
    StockfishNotConfiguredError,
    shutdown_stockfish_evaluator,
)
from app.explain.queue import get_explanation_worker
from app.openings.catalog import ensure_catalog_built
from app.openings.eco import ensure_eco_loaded

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Create and configure the Blunderproof FastAPI application."""
    settings = get_settings()
    configure_logging(settings.log_level)
    engine_mode = settings.resolved_engine_mode
    rate_limiter = (
        InMemoryRateLimiter(settings.rate_limit_per_minute)
        if settings.rate_limit_per_minute > 0
        else None
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        get_engine()
        try:
            with get_session_factory()() as db:
                loaded_eco = ensure_eco_loaded(db)
                if loaded_eco > 0:
                    logger.info("Auto-loaded ECO positions", extra={"count": loaded_eco})
                built_catalog = ensure_catalog_built(db)
                if built_catalog > 0:
                    logger.info("Auto-built openings catalog", extra={"families": built_catalog})
        except SQLAlchemyError:
            logger.debug("Skipping ECO/catalog auto-load (database not migrated yet)")
        worker = get_analysis_worker() if engine_mode == "native" else None
        explain_worker = get_explanation_worker()
        if worker is not None:
            worker.start()
        explain_worker.start()
        logger.info("Blunderproof API started", extra={"engine_mode": engine_mode})
        try:
            yield
        finally:
            explain_worker.stop()
            if worker is not None:
                worker.stop()
            if engine_mode == "native":
                shutdown_stockfish_evaluator()
            logger.info("Blunderproof API shutting down")

    application = FastAPI(
        title="Blunderproof API",
        version="0.1.0",
        description="Local chess coach backend",
        lifespan=lifespan,
    )

    @application.middleware("http")
    async def enforce_security_and_rate_limit(request: Request, call_next):
        path = request.url.path
        if request.method != "OPTIONS" and path.startswith("/api") and path != "/api/health":
            if settings.app_token and not verify_bearer_token(
                request.headers.get("authorization"), settings.app_token
            ):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Authentication required."},
                    headers={"WWW-Authenticate": "Bearer"},
                )

            if rate_limiter is not None:
                client_host = request.client.host if request.client else "unknown"
                allowed, retry_after = rate_limiter.allow(client_host)
                if not allowed:
                    return JSONResponse(
                        status_code=429,
                        content={"detail": "Rate limit exceeded. Try again shortly."},
                        headers={"Retry-After": str(retry_after)},
                    )

        return await call_next(request)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.resolved_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(api_router)

    @application.exception_handler(StockfishNotConfiguredError)
    async def handle_stockfish_not_configured(
        _request: Request, exc: StockfishNotConfiguredError
    ) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @application.exception_handler(StockfishError)
    async def handle_stockfish_error(_request: Request, exc: StockfishError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    return application


app = create_app()
