"""Analysis queue, job status, and what-if position evaluation endpoints."""

import chess
from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.queue import AnalysisWorker
from app.api.deps import get_app_settings, get_db, get_evaluator, get_worker
from app.api.schemas import (
    AnalysisJobOut,
    AnalyzeRecentRequest,
    AnalyzeRecentResponse,
    AnalyzeRequest,
    EvalLineOut,
    EvalRequest,
    EvalResponse,
)
from app.core.config import Settings
from app.db.models import AnalysisJob, Game
from app.engine.base import Evaluator
from app.engine.cache import evaluate_with_cache
from app.engine.stockfish import StockfishError, StockfishNotConfiguredError

router = APIRouter(tags=["analysis"])


@router.post("/games/{game_id}/analyze", response_model=AnalysisJobOut)
def enqueue_game_analysis(
    game_id: int,
    payload: AnalyzeRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    worker: AnalysisWorker = Depends(get_worker),
) -> AnalysisJobOut:
    """Queue a single game for background Stockfish analysis."""
    req = payload or AnalyzeRequest()
    depth = 10 if req.quick else settings.engine_depth
    try:
        job = worker.enqueue_game(db, game_id, depth=depth)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return AnalysisJobOut.model_validate(job)


@router.post("/analyze/recent", response_model=AnalyzeRecentResponse)
def enqueue_recent_analysis(
    payload: AnalyzeRecentRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    worker: AnalysisWorker = Depends(get_worker),
) -> AnalyzeRecentResponse:
    """Queue up to n most recent games (skipping already analyzed games)."""
    req = payload or AnalyzeRecentRequest()
    depth = 10 if req.quick else settings.engine_depth

    games = list(
        db.scalars(
            select(Game)
            .where(Game.analysis_status != "done")
            .order_by(Game.played_at.desc().nulls_last(), Game.id.desc())
            .limit(req.n)
        ).all()
    )

    jobs: list[AnalysisJobOut] = []
    for game in games:
        job = worker.enqueue_game(db, game.id, depth=depth)
        jobs.append(AnalysisJobOut.model_validate(job))

    return AnalyzeRecentResponse(queued_count=len(jobs), jobs=jobs)


@router.get("/jobs", response_model=list[AnalysisJobOut])
def list_analysis_jobs(
    db: Session = Depends(get_db),
) -> list[AnalysisJobOut]:
    """List recent analysis jobs and their progress."""
    rows = db.scalars(
        select(AnalysisJob).order_by(AnalysisJob.id.desc()).limit(50)
    ).all()
    return [AnalysisJobOut.model_validate(r) for r in rows]


@router.post("/eval", response_model=EvalResponse)
def evaluate_position(
    payload: EvalRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    evaluator: Evaluator = Depends(get_evaluator),
) -> EvalResponse:
    """Evaluate a single FEN position (cached by FEN + depth) for what-if exploration."""
    try:
        chess.Board(payload.fen)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid FEN: {exc}",
        ) from exc

    depth = payload.depth or settings.engine_depth
    try:
        lines = evaluate_with_cache(
            db,
            evaluator,
            payload.fen,
            depth=depth,
            multipv=payload.multipv,
        )
    except StockfishNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except StockfishError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    return EvalResponse(
        fen=payload.fen,
        depth=depth,
        lines=[
            EvalLineOut(move_uci=ln.move_uci, cp=ln.cp, mate=ln.mate, pv=ln.pv)
            for ln in lines
        ],
    )
