"""Shared Chess.com sync orchestration used by both API endpoints and CLI."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.settings_store import read_runtime_settings
from app.db.models import Game
from app.fetcher.chesscom import ChessComError, ChessComFetcher
from app.fetcher.ingest import IngestResult, ingest_chesscom_games


def sync_chesscom_account(
    db: Session,
    env_settings: Settings,
    fetcher: ChessComFetcher,
    *,
    username: str | None = None,
    limit: int | None = None,
    time_class: str | None = None,
) -> IngestResult:
    """Fetch recent qualifying games from Chess.com and ingest unseen games."""
    runtime = read_runtime_settings(db, env_settings)
    target_user = (username if username is not None else runtime.username).strip()
    if not target_user:
        raise ChessComError(
            "Chess.com username is not configured. Set CHESSCOM_USERNAME or update /api/settings."
        )

    target_limit = limit if limit is not None else runtime.recent_games_limit
    target_time_class = (
        (time_class if time_class is not None else runtime.time_class).strip().lower()
    )

    existing_ids = {
        ext_id
        for ext_id in db.scalars(
            select(Game.external_id).where(Game.external_id.is_not(None))
        ).all()
        if ext_id
    }

    fetched = fetcher.fetch_recent_games(
        target_user,
        limit=target_limit,
        time_class=target_time_class,
        existing_external_ids=existing_ids,
    )

    return ingest_chesscom_games(
        db,
        fetched.games,
        my_username=target_user,
        pre_duplicates=fetched.duplicates,
        pre_skipped_reasons=fetched.skipped_reasons,
    )
