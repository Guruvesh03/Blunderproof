"""Statistics endpoints for clock, blunder patterns, and training focus."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.analysis.clock import compute_clock_stats
from app.analysis.patterns import compute_focus_recommendation, compute_patterns_stats
from app.api.deps import get_app_settings, get_db, get_llm_gateway
from app.api.schemas import (
    ClockStatsOut,
    FocusOut,
    OpeningsReportOut,
    PatternsStatsOut,
)
from app.core.config import Settings
from app.core.settings_store import read_runtime_settings
from app.llm.client import LlmGateway
from app.openings.report import compute_openings_report

router = APIRouter(prefix="/stats", tags=["stats"])


def _resolve_last(db: Session, env_settings: Settings, last: int | None) -> int:
    if last is not None:
        return last
    return read_runtime_settings(db, env_settings).recent_games_limit


@router.get("/clock", response_model=ClockStatsOut)
def get_clock_stats(
    last: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
) -> ClockStatsOut:
    """Return clock and time-trouble analytics across analyzed games among the last N."""
    return ClockStatsOut.model_validate(compute_clock_stats(db, last=last))


@router.get("/patterns", response_model=PatternsStatsOut)
def get_patterns_stats(
    last: int | None = Query(default=None, ge=1, le=200),
    db: Session = Depends(get_db),
    env_settings: Settings = Depends(get_app_settings),
) -> PatternsStatsOut:
    """Return cross-game blunder patterns, phase/color/opening rates, trends, and motifs."""
    target_last = _resolve_last(db, env_settings, last)
    data = compute_patterns_stats(db, last=target_last)
    data.pop("_examples_by_category", None)
    return PatternsStatsOut.model_validate(data)


@router.get("/focus", response_model=FocusOut)
def get_focus_recommendation(
    last: int | None = Query(default=None, ge=1, le=200),
    db: Session = Depends(get_db),
    env_settings: Settings = Depends(get_app_settings),
    gateway: LlmGateway = Depends(get_llm_gateway),
) -> FocusOut:
    """Return rule-based training focus with concrete evidence and optional cached coach note."""
    target_last = _resolve_last(db, env_settings, last)
    data = compute_focus_recommendation(
        db,
        last=target_last,
        include_llm=True,
        gateway=gateway,
        env_settings=env_settings,
    )
    return FocusOut.model_validate(data)


@router.get("/openings", response_model=OpeningsReportOut)
def get_openings_report(
    db: Session = Depends(get_db),
) -> OpeningsReportOut:
    """Return repertoire report across all stored games grouped by opening family and side."""
    return OpeningsReportOut.model_validate(compute_openings_report(db))
