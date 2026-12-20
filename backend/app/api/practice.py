"""Opening Practice Engine API endpoints."""

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_db, get_evaluator
from app.api.schemas import (
    PracticeCoachMoveOut,
    PracticeCoachMoveRequest,
    PracticeCreateRequest,
    PracticeDeviationResolveRequest,
    PracticeDifficultyOut,
    PracticeEngineMoveRequest,
    PracticeHistoryOut,
    PracticeMoveRequest,
    PracticeRecommendationsResponse,
    PracticeRestartRequest,
    PracticeSessionOut,
    PracticeVariationOut,
)
from app.core.config import Settings
from app.engine.base import (
    DIFFICULTY_PROFILES,
    STOCKFISH_UCI_ELO_MAX,
    STOCKFISH_UCI_ELO_MIN,
    Evaluator,
)
from app.engine.stockfish import StockfishError, StockfishNotConfiguredError
from app.practice.coaching import coach_practice_move
from app.practice.service import (
    PracticeStateConflictError,
    PracticeValidationError,
    apply_engine_move_to_session,
    claim_draw_practice_session,
    create_practice_session,
    get_practice_recommendations,
    get_practice_session,
    list_family_variations,
    list_practice_history,
    next_queue_session,
    resign_practice_session,
    resolve_deviation,
    restart_practice_session,
    submit_user_move,
    undo_practice_move,
)

router = APIRouter(prefix="/practice", tags=["practice"])


def _optional_report_evaluator(settings: Settings) -> Evaluator | None:
    """Return evaluator for optional post-game inaccuracy checking when configured."""
    if settings.resolved_engine_mode == "browser":
        return None
    try:
        return get_evaluator()
    except StockfishError:
        return None


@router.get("/difficulties", response_model=list[PracticeDifficultyOut])
def get_practice_difficulties(
    settings: Settings = Depends(get_app_settings),
) -> list[PracticeDifficultyOut]:
    """List available engine difficulty profiles and supported custom UCI_Elo bounds."""
    elo_min, elo_max = STOCKFISH_UCI_ELO_MIN, STOCKFISH_UCI_ELO_MAX
    ev = _optional_report_evaluator(settings)
    if ev is not None:
        try:
            elo_min, elo_max = ev.get_elo_range()
        except Exception:
            pass
    return [
        PracticeDifficultyOut(
            id=p.id,
            label=p.label,
            depth=p.depth,
            skill_level=p.skill_level,
            uci_elo=p.uci_elo,
            elo_min=elo_min,
            elo_max=elo_max,
        )
        for p in DIFFICULTY_PROFILES.values()
    ]


@router.get("/openings/{family_id}/variations", response_model=list[PracticeVariationOut])
def get_family_practice_variations(
    family_id: str,
    db: Session = Depends(get_db),
) -> list[PracticeVariationOut]:
    """Return legal variations from the Openings Catalog for one family."""
    try:
        rows = list_family_variations(db, family_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return [PracticeVariationOut(**row) for row in rows]


@router.get("/recommendations", response_model=PracticeRecommendationsResponse)
def get_recommendations(
    limit: int = Query(default=6, ge=1, le=20),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PracticeRecommendationsResponse:
    """Return personalized practice recommendations based strictly on stored game history."""
    data = get_practice_recommendations(db, settings, limit=limit)
    return PracticeRecommendationsResponse(**data)


@router.get("/history", response_model=PracticeHistoryOut)
def get_history(
    family_id: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
) -> PracticeHistoryOut:
    """List stored practice sessions and recently practiced openings."""
    data = list_practice_history(db, family_id=family_id, limit=limit)
    return PracticeHistoryOut(**data)


@router.post("/sessions", response_model=PracticeSessionOut, status_code=status.HTTP_201_CREATED)
def post_create_session(
    payload: PracticeCreateRequest,
    db: Session = Depends(get_db),
) -> PracticeSessionOut:
    """Create a new full-game opening practice session."""
    try:
        data = create_practice_session(
            db,
            family_id=payload.family_id,
            variation_mode=payload.variation_mode,
            variation_id=payload.variation_id,
            user_side=payload.user_side,
            difficulty=payload.difficulty,
            opponent_elo=payload.opponent_elo,
            mode=payload.mode,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (PracticeValidationError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return PracticeSessionOut(**data)


@router.get("/sessions/{session_id}", response_model=PracticeSessionOut)
def get_session(
    session_id: int,
    reveal_expected: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> PracticeSessionOut:
    """Retrieve a single practice session by ID."""
    try:
        data = get_practice_session(db, session_id, reveal_expected=reveal_expected)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return PracticeSessionOut(**data)


@router.post("/sessions/{session_id}/move", response_model=PracticeSessionOut)
def post_user_move(
    session_id: int,
    payload: PracticeMoveRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PracticeSessionOut:
    """Validate and apply a user move inside a practice session."""
    try:
        data = submit_user_move(
            db,
            session_id,
            move_str=payload.move,
            expected_version=payload.expected_version,
            evaluator=_optional_report_evaluator(settings),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PracticeStateConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except PracticeValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return PracticeSessionOut(**data)


@router.post("/sessions/{session_id}/resolve-deviation", response_model=PracticeSessionOut)
def post_resolve_deviation(
    session_id: int,
    payload: PracticeDeviationResolveRequest,
    db: Session = Depends(get_db),
) -> PracticeSessionOut:
    """Retry the position, continue in free play, or restart after an opening deviation."""
    try:
        data = resolve_deviation(
            db,
            session_id,
            action=payload.action,
            expected_version=payload.expected_version,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PracticeStateConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except PracticeValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return PracticeSessionOut(**data)


@router.post("/sessions/{session_id}/engine-move", response_model=PracticeSessionOut)
def post_engine_move(
    session_id: int,
    payload: PracticeEngineMoveRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    evaluator: Evaluator = Depends(get_evaluator),
) -> PracticeSessionOut:
    """Compute and play the computer's engine move once the opening sequence completes."""
    req = payload or PracticeEngineMoveRequest()
    try:
        data = apply_engine_move_to_session(
            db,
            session_id,
            evaluator=None if req.browser_move_uci else evaluator,
            browser_move_uci=req.browser_move_uci,
            expected_version=req.expected_version,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PracticeStateConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except PracticeValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except StockfishNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except StockfishError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return PracticeSessionOut(**data)


@router.post("/sessions/{session_id}/undo", response_model=PracticeSessionOut)
def post_undo(
    session_id: int,
    db: Session = Depends(get_db),
) -> PracticeSessionOut:
    """Undo back to the user's previous move cleanly."""
    try:
        data = undo_practice_move(db, session_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PracticeStateConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return PracticeSessionOut(**data)


@router.post("/sessions/{session_id}/restart", response_model=PracticeSessionOut)
def post_restart(
    session_id: int,
    payload: PracticeRestartRequest | None = Body(default=None),
    db: Session = Depends(get_db),
) -> PracticeSessionOut:
    """Restart the variation or switch cleanly to another variation."""
    req = payload or PracticeRestartRequest()
    try:
        data = restart_practice_session(db, session_id, variation_id=req.variation_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return PracticeSessionOut(**data)


@router.post("/sessions/{session_id}/resign", response_model=PracticeSessionOut)
def post_resign(
    session_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PracticeSessionOut:
    """Resign the current practice game and generate post-game report."""
    try:
        data = resign_practice_session(
            db,
            session_id,
            evaluator=_optional_report_evaluator(settings),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return PracticeSessionOut(**data)


@router.post("/sessions/{session_id}/claim-draw", response_model=PracticeSessionOut)
def post_claim_draw(
    session_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PracticeSessionOut:
    """Claim a legal draw (threefold repetition or 50-move rule)."""
    try:
        data = claim_draw_practice_session(
            db,
            session_id,
            evaluator=_optional_report_evaluator(settings),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PracticeStateConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return PracticeSessionOut(**data)


@router.post("/sessions/{session_id}/next-variation", response_model=PracticeSessionOut)
def post_next_variation(
    session_id: int,
    db: Session = Depends(get_db),
) -> PracticeSessionOut:
    """Launch the next variation session in an 'all variations' practice sequence."""
    try:
        data = next_queue_session(db, session_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PracticeStateConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return PracticeSessionOut(**data)


@router.post("/sessions/{session_id}/coach-move", response_model=PracticeCoachMoveOut)
def post_coach_move(
    session_id: int,
    payload: PracticeCoachMoveRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PracticeCoachMoveOut:
    """Evaluate a user move and return structured beginner-friendly coaching if warranted."""
    req = payload or PracticeCoachMoveRequest()
    try:
        data = coach_practice_move(
            db,
            session_id,
            ply=req.ply,
            use_llm=req.use_llm,
            evaluator=_optional_report_evaluator(settings),
            browser_evaluations=req.evaluations,
            env_settings=settings,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PracticeValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return PracticeCoachMoveOut(**data)
