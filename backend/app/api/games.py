"""Game listing, detail, and PGN import endpoints."""

import io
import json

import chess.pgn
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.analysis.clock import compute_game_clock_analytics
from app.api.deps import get_app_settings, get_db
from app.api.schemas import (
    GameClockSummaryOut,
    GameDetail,
    GameListResponse,
    GameSummary,
    GameSummaryCoachOut,
    ImportPgnRequest,
    IngestResponse,
    MoveCoachOut,
    MoveOut,
)
from app.core.config import Settings
from app.core.settings_store import read_runtime_settings
from app.db.models import Explanation, Game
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
    """Return a single game with its ordered moves and clock analytics."""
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
    summary = GameSummary.model_validate(game)

    expl_rows = list(
        db.scalars(
            select(Explanation)
            .where(Explanation.game_id == game_id)
            .order_by(Explanation.id.desc())
        ).all()
    )
    move_coach_by_ply: dict[int, MoveCoachOut] = {}
    game_summary_out: GameSummaryCoachOut | None = None
    for row in expl_rows:
        if row.kind == "move" and row.ply is not None and row.ply not in move_coach_by_ply:
            try:
                parsed_move = json.loads(row.text)
                move_coach_by_ply[row.ply] = MoveCoachOut(
                    explanation=str(parsed_move.get("explanation") or ""),
                    lesson=str(parsed_move.get("lesson") or ""),
                    pattern=str(parsed_move.get("pattern") or ""),
                    provider=row.provider,
                    model=row.model,
                )
            except (json.JSONDecodeError, TypeError):
                pass
        elif row.kind == "game" and game_summary_out is None:
            try:
                parsed_sum = json.loads(row.text)
                game_summary_out = GameSummaryCoachOut(
                    strengths=[str(x) for x in parsed_sum.get("strengths", [])],
                    recurring_problems=[
                        str(x) for x in parsed_sum.get("recurring_problems", [])
                    ],
                    practice_focus=str(parsed_sum.get("practice_focus") or ""),
                    provider=row.provider,
                    model=row.model,
                )
            except (json.JSONDecodeError, TypeError):
                pass

    moves_out: list[MoveOut] = []
    for m in sorted(game.moves, key=lambda mv: mv.ply):
        mv_out = MoveOut.model_validate(m)
        mv_out.coach_explanation = move_coach_by_ply.get(m.ply)
        moves_out.append(mv_out)

    clock_summary = GameClockSummaryOut.model_validate(compute_game_clock_analytics(game))
    return GameDetail(
        **summary.model_dump(),
        pgn=game.pgn,
        moves=moves_out,
        clock_summary=clock_summary,
        game_summary=game_summary_out,
    )


def _format_pgn_eval(cp: int | None, mate: int | None) -> str | None:
    if mate is not None:
        if mate == 0:
            return "#"
        return f"#{mate}" if mate > 0 else f"-#{abs(mate)}"
    if cp is not None:
        return f"{cp / 100:+.2f}"
    return None


@router.get("/{game_id}/export.pgn")
def export_game_pgn(
    game_id: int,
    db: Session = Depends(get_db),
) -> Response:
    """Export an annotated PGN containing per-move evaluations and template comments."""
    game = db.scalar(
        select(Game).options(selectinload(Game.moves)).where(Game.id == game_id)
    )
    if game is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Game {game_id} not found.",
        )

    parsed = chess.pgn.read_game(io.StringIO(game.pgn))
    if parsed is None:
        parsed = chess.pgn.Game()

    if game.eco:
        parsed.headers["ECO"] = game.eco
    if game.opening_name:
        parsed.headers["Opening"] = game.opening_name

    moves_by_ply = {m.ply: m for m in game.moves}
    for idx, node in enumerate(parsed.mainline(), start=1):
        mv = moves_by_ply.get(idx)
        if mv is None:
            continue
        parts: list[str] = []
        eval_str = _format_pgn_eval(mv.eval_after_cp, mv.mate_after)
        if eval_str is not None:
            parts.append(f"[%eval {eval_str}]")
        if mv.template_text:
            clean_text = mv.template_text.replace("{", "(").replace("}", ")")
            parts.append(clean_text)
        if parts:
            node.comments.append(" ".join(parts))

    exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
    pgn_content = parsed.accept(exporter).strip() + "\n"
    return Response(
        content=pgn_content,
        media_type="application/x-chess-pgn",
        headers={
            "Content-Disposition": f'attachment; filename="blunderproof-game-{game_id}.pgn"'
        },
    )
