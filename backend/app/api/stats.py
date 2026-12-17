"""Statistics endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.analysis.clock import compute_clock_stats
from app.api.deps import get_db
from app.api.schemas import ClockStatsOut

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("/clock", response_model=ClockStatsOut)
def get_clock_stats(
    last: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
) -> ClockStatsOut:
    """Return clock and time-trouble analytics across analyzed games among the last N."""
    return ClockStatsOut.model_validate(compute_clock_stats(db, last=last))
