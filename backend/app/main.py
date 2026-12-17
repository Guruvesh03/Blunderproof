"""FastAPI application entrypoint."""

from contextlib import asynccontextmanager
import logging
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.analysis.queue import get_analysis_worker
from app.api import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_engine
from app.engine.stockfish import shutdown_stockfish_evaluator
from app.explain.queue import get_explanation_worker

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Create and configure the Blunderproof FastAPI application."""
    settings = get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        get_engine()
        worker = get_analysis_worker()
        explain_worker = get_explanation_worker()
        worker.start()
        explain_worker.start()
        logger.info("Blunderproof API started")
        try:
            yield
        finally:
            explain_worker.stop()
            worker.stop()
            shutdown_stockfish_evaluator()
            logger.info("Blunderproof API shutting down")

    application = FastAPI(
        title="Blunderproof API",
        version="0.1.0",
        description="Local chess coach backend",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(api_router)
    return application


app = create_app()
