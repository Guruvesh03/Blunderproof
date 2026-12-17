"""FastAPI dependency providers."""

from collections.abc import Generator

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.fetcher.chesscom import ChessComFetcher

__all__ = ["get_db", "get_app_settings", "get_chesscom_fetcher"]


def get_app_settings() -> Settings:
    """Return cached application settings."""
    return get_settings()


def get_chesscom_fetcher() -> Generator[ChessComFetcher, None, None]:
    """Provide a ChessComFetcher instance closed after request completion."""
    settings = get_settings()
    with ChessComFetcher(user_agent=settings.chesscom_user_agent) as fetcher:
        yield fetcher
