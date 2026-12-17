"""FastAPI dependency providers."""

from collections.abc import Generator

from app.analysis.queue import AnalysisWorker, get_analysis_worker
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.engine.base import Evaluator
from app.engine.stockfish import get_stockfish_evaluator
from app.fetcher.chesscom import ChessComFetcher
from app.llm.client import LlmGateway

__all__ = [
    "get_db",
    "get_app_settings",
    "get_chesscom_fetcher",
    "get_evaluator",
    "get_worker",
    "get_llm_gateway",
]


def get_app_settings() -> Settings:
    """Return cached application settings."""
    return get_settings()


def get_chesscom_fetcher() -> Generator[ChessComFetcher, None, None]:
    """Provide a ChessComFetcher instance closed after request completion."""
    settings = get_settings()
    with ChessComFetcher(user_agent=settings.chesscom_user_agent) as fetcher:
        yield fetcher


def get_evaluator() -> Evaluator:
    """Return the configured singleton position evaluator."""
    return get_stockfish_evaluator(get_settings())


def get_worker() -> AnalysisWorker:
    """Return the singleton background analysis worker."""
    return get_analysis_worker()


def get_llm_gateway() -> LlmGateway:
    """Return configured LLM gateway."""
    return LlmGateway(settings=get_settings())
