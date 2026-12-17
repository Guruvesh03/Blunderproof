"""LLM explanation, Ask Coach, and usage endpoints."""

import chess
from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_db, get_evaluator, get_llm_gateway
from app.api.schemas import (
    AskRequest,
    AskResponse,
    ExplainMoveRequest,
    ExplainMoveResponse,
    LlmUsageOut,
)
from app.core.config import Settings
from app.engine.base import Evaluator
from app.explain.service import (
    AskDailyLimitError,
    ask_position_question,
    explain_single_move,
    get_llm_usage_summary,
)
from app.llm.client import LlmGateway

router = APIRouter(tags=["explain"])


@router.post("/moves/{game_id}/{ply}/explain", response_model=ExplainMoveResponse)
def explain_move_endpoint(
    game_id: int,
    ply: int,
    payload: ExplainMoveRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    gateway: LlmGateway = Depends(get_llm_gateway),
) -> ExplainMoveResponse:
    """Generate or return cached move explanation (on-demand, bypasses batching)."""
    req = payload or ExplainMoveRequest()
    try:
        res = explain_single_move(
            db,
            game_id,
            ply,
            deep=req.deep,
            gateway=gateway,
            env_settings=settings,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return ExplainMoveResponse.model_validate(res)


@router.post("/ask", response_model=AskResponse)
def ask_coach_endpoint(
    payload: AskRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    evaluator: Evaluator = Depends(get_evaluator),
    gateway: LlmGateway = Depends(get_llm_gateway),
) -> AskResponse:
    """Answer a question about a position using structured facts and validated moves."""
    try:
        chess.Board(payload.fen)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid FEN: {exc}",
        ) from exc

    try:
        res = ask_position_question(
            db,
            fen=payload.fen,
            question=payload.question,
            evaluator=evaluator,
            gateway=gateway,
            env_settings=settings,
        )
    except AskDailyLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    return AskResponse.model_validate(res)


@router.get("/llm/usage", response_model=LlmUsageOut)
def llm_usage_endpoint(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    gateway: LlmGateway = Depends(get_llm_gateway),
) -> LlmUsageOut:
    """Return today's LLM request/token counters and provider readiness."""
    return LlmUsageOut.model_validate(
        get_llm_usage_summary(db, gateway=gateway, env_settings=settings)
    )
