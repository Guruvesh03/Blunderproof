"""Drills endpoints: generation, Leitner queue, and Stockfish-graded answers."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_db, get_evaluator
from app.api.schemas import (
    DrillAnswerOut,
    DrillAnswerRequest,
    DrillGenerateOut,
    DrillNextOut,
)
from app.core.config import Settings
from app.drills.service import (
    DrillNotFoundError,
    IllegalDrillMoveError,
    generate_drills,
    get_next_drill,
    submit_drill_answer,
)
from app.engine.base import EvalLine, Evaluator
from app.engine.stockfish import StockfishError, StockfishNotConfiguredError

router = APIRouter(prefix="/drills", tags=["drills"])


def _parse_exclude_ids(raw: str | None) -> list[int]:
    if not raw:
        return []
    result: list[int] = []
    for part in raw.split(","):
        piece = part.strip()
        if piece.isdigit():
            result.append(int(piece))
    return result


@router.post("/generate", response_model=DrillGenerateOut)
def post_generate_drills(
    db: Session = Depends(get_db),
) -> DrillGenerateOut:
    """Generate deduplicated drills from analyzed mistakes, blunders, and missed wins."""
    return DrillGenerateOut(**generate_drills(db))


@router.get("/next", response_model=DrillNextOut)
def get_next_due_drill(
    category: str | None = Query(default=None),
    exclude: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> DrillNextOut:
    """Return the next due drill (Leitner schedule), falling back to new drills."""
    data = get_next_drill(
        db,
        category=category,
        exclude_ids=_parse_exclude_ids(exclude),
    )
    return DrillNextOut(**data)


@router.post("/{drill_id}/answer", response_model=DrillAnswerOut)
def post_drill_answer(
    drill_id: int,
    payload: DrillAnswerRequest,
    db: Session = Depends(get_db),
    evaluator: Evaluator = Depends(get_evaluator),
    env_settings: Settings = Depends(get_app_settings),
) -> DrillAnswerOut:
    """Check move legality, evaluate at depth 12, update Leitner review, and return verdict."""
    precomputed = (
        [
            (
                item.fen,
                item.depth or 12,
                [
                    EvalLine(move_uci=ln.move_uci, cp=ln.cp, mate=ln.mate, pv=ln.pv)
                    for ln in item.lines
                ],
            )
            for item in payload.evaluations
        ]
        if payload.evaluations
        else None
    )
    try:
        result = submit_drill_answer(
            db,
            evaluator,
            drill_id=drill_id,
            move_uci=payload.move_uci,
            time_ms=payload.time_ms,
            time_limit_ms=payload.time_limit_ms,
            precomputed_evals=precomputed,
            env_settings=env_settings,
        )
    except DrillNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except IllegalDrillMoveError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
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

    return DrillAnswerOut(**result)
