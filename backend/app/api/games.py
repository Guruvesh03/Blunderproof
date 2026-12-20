"""Game listing, detail, and PGN import endpoints."""

import io
import json

import chess
import chess.pgn
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.analysis.clock import compute_game_clock_analytics
from app.analysis.review_summary import compute_review_summary, extract_best_line_list
from app.analysis.service import store_precomputed_position
from app.api.deps import get_app_settings, get_db, get_evaluator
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
    ReviewSummaryOut,
    TryAgainOut,
    TryAgainRequest,
)
from app.core.config import Settings
from app.core.settings_store import read_runtime_settings
from app.db.models import Explanation, Game, Move
from app.drills.service import ACCEPTED_WIN_PCT_LOSS, _evaluate_resulting_win_pct
from app.engine.base import EvalLine, Evaluator
from app.engine.stockfish import StockfishError, StockfishNotConfiguredError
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


@router.get("/{game_id}/review-summary", response_model=ReviewSummaryOut)
def get_game_review_summary(
    game_id: int,
    db: Session = Depends(get_db),
) -> ReviewSummaryOut:
    """Return pure Review summary computed strictly from stored moves."""
    game = db.scalar(
        select(Game).options(selectinload(Game.moves)).where(Game.id == game_id)
    )
    if game is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Game {game_id} not found.",
        )
    return ReviewSummaryOut(**compute_review_summary(game))


@router.post("/{game_id}/moves/{ply}/try-again", response_model=TryAgainOut)
def post_try_again_move(
    game_id: int,
    ply: int,
    payload: TryAgainRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> TryAgainOut:
    """Judge a retried move from fen_before using drill grading (< 5 win% loss via cache)."""
    move = db.scalar(
        select(Move).where(Move.game_id == game_id, Move.ply == ply)
    )
    if move is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Move ply {ply} not found in game {game_id}.",
        )

    board = chess.Board(move.fen_before)
    norm_uci = payload.move_uci.strip().lower()
    try:
        played_move = chess.Move.from_uci(norm_uci)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid UCI move '{payload.move_uci}'.",
        ) from exc
    if played_move not in board.legal_moves:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Move '{payload.move_uci}' is not legal in this position.",
        )

    played_san = board.san(played_move)
    board_after = board.copy()
    board_after.push(played_move)
    played_after_fen = board_after.fen()

    if payload.evaluations:
        for item in payload.evaluations:
            lines = [
                EvalLine(move_uci=ln.move_uci, cp=ln.cp, mate=ln.mate, pv=list(ln.pv))
                for ln in item.lines
            ]
            if lines:
                store_precomputed_position(db, item.fen, int(item.depth or 12), lines)
        db.commit()

    evaluator: Evaluator | None = None
    if settings.resolved_engine_mode != "browser":
        try:
            evaluator = get_evaluator()
        except StockfishError:
            evaluator = None

    best_uci = move.best_uci or ""
    best_line = extract_best_line_list(move)

    # Check if already cached in positions table before requiring live Stockfish.
    from app.db.models import Position

    def _win_pct_for_fen(target_fen: str) -> float | None:
        if evaluator is not None:
            try:
                return _evaluate_resulting_win_pct(
                    db, evaluator, target_fen, mover_color=move.color
                )
            except (StockfishError, StockfishNotConfiguredError):
                pass
        cached_row = db.scalar(
            select(Position).where(Position.fen == target_fen).order_by(Position.depth.desc())
        )
        if cached_row is not None:
            try:
                from app.analysis.classify import eval_to_mover_win_pct

                raw = json.loads(cached_row.multipv_json)
                if raw and isinstance(raw, list):
                    top = raw[0]
                    b_after = chess.Board(target_fen)
                    return eval_to_mover_win_pct(
                        top.get("cp"),
                        top.get("mate"),
                        mover_color=move.color,
                        turn_after_is_white=(b_after.turn == chess.WHITE),
                    )
            except (json.JSONDecodeError, TypeError, ValueError):
                pass
        return None

    # Exact top move always accepted without needing engine evaluation.
    if best_uci and played_move.uci() == best_uci:
        base_pct = float(move.win_pct_before if move.win_pct_before is not None else 50.0)
        return TryAgainOut(
            game_id=game_id,
            ply=ply,
            accepted=True,
            played_uci=played_move.uci(),
            played_san=played_san,
            best_uci=best_uci,
            best_san=move.best_san,
            best_line=best_line,
            win_pct_loss=0.0,
            played_win_pct=round(base_pct, 2),
            best_win_pct=round(base_pct, 2),
            reason=f"{played_san} matches Stockfish's top choice.",
        )

    played_win_pct = _win_pct_for_fen(played_after_fen)
    if played_win_pct is None and played_move.uci() == move.uci and move.win_pct_after is not None:
        played_win_pct = float(move.win_pct_after)

    if played_win_pct is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Engine evaluation unavailable for this candidate move.",
        )

    best_win_pct: float | None = None
    if best_uci:
        try:
            bm = chess.Move.from_uci(best_uci)
            if bm in board.legal_moves:
                bb = board.copy()
                bb.push(bm)
                best_win_pct = _win_pct_for_fen(bb.fen())
        except ValueError:
            best_win_pct = None
    if best_win_pct is None:
        best_win_pct = float(move.win_pct_before if move.win_pct_before is not None else played_win_pct)

    win_loss = max(0.0, best_win_pct - played_win_pct)
    accepted = win_loss < ACCEPTED_WIN_PCT_LOSS

    if accepted:
        reason = f"{played_san} keeps the position solid (loss {win_loss:.1f} win%, within the {ACCEPTED_WIN_PCT_LOSS:.0f}% tolerance)."
    elif played_move.uci() == move.uci:
        reason = f"{played_san} was the move played in the game (loses {win_loss:.1f} win%). Try another candidate or reveal the best line."
    else:
        reason = f"{played_san} drops {win_loss:.1f} win% compared to the best move ({move.best_san or best_uci}). Retry or reveal the best line."

    return TryAgainOut(
        game_id=game_id,
        ply=ply,
        accepted=accepted,
        played_uci=played_move.uci(),
        played_san=played_san,
        best_uci=best_uci or None,
        best_san=move.best_san,
        best_line=best_line,
        win_pct_loss=round(win_loss, 2),
        played_win_pct=round(played_win_pct, 2),
        best_win_pct=round(best_win_pct, 2),
        reason=reason,
    )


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
