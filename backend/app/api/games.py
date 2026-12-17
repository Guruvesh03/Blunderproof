"""Game listing, detail, and PGN import endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_app_settings, get_db
from app.api.schemas import (
    GameDetail,
    GameListResponse,
    GameSummary,
    ImportPgnRequest,
    IngestResponse,
)
from app.core.config import Settings
from app.core.settings_store import read_runtime_settings
from app.db.models import Game
from app.fetcher.ingest import ingest_pgn

router = APIRouter(prefix="/games", tags=["games"])


@router.post("/import-pgn", response_model=IngestResponse)
def import_pgn(
    payload: ImportPgnRequest,
    db: Session = Depends(get_db),
    env_settings: Settings = Depends(get_app_settings),
) -> IngestResponse:
    """Parse and import single- or multi-game PGN text."""
    if not payload.pgn.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PGN text must not be empty.",
        )

    runtime = read_runtime_settings(db, env_settings)
    username = (
        payload.my_username if payload.my_username is not None else runtime.username
    )
    result = ingest_pgn(db, payload.pgn, my_username=username)
    return IngestResponse(
        imported=result.imported,
        duplicates=result.duplicates,
        skipped=result.skipped,
        skipped_reasons=result.skipped_reasons,
        game_ids=result.game_ids,
    )


@router.get("", response_model=GameListResponse)
def list_games(
    time_class: str | None = Query(default=None),
    color: str | None = Query(default=None),
    result: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> GameListResponse:
    """List imported games with optional filtering and pagination."""
    filters = []
    if time_class:
        filters.append(Game.time_class == time_class.strip().lower())
    if color:
        filters.append(Game.my_color == color.strip().lower())
    if result:
        filters.append(Game.result == result.strip().lower())
    if status_filter:
        filters.append(Game.analysis_status == status_filter.strip().lower())

    count_stmt = select(func.count(Game.id)).where(*filters)
    total = int(db.scalar(count_stmt) or 0)

    items_stmt = (
        select(Game)
        .where(*filters)
        .order_by(Game.played_at.desc().nulls_last(), Game.id.desc())
        .limit(limit)
        .offset(offset)
    )
    games = db.scalars(items_stmt).all()

    return GameListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[GameSummary.model_validate(g) for g in games],
    )


@router.get("/{game_id}", response_model=GameDetail)
def get_game(
    game_id: int,
    db: Session = Depends(get_db),
) -> GameDetail:
    """Return a single game with its ordered moves."""
    stmt = (
        select(Game)
        .options(selectinload(Game.moves))
        .where(Game.id == game_id)
    )
    game = db.scalar(stmt)
    if game is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Game {game_id} not found.",
        )
    return GameDetail.model_validate(game)
