"""Openings report, Academy course catalog, and spaced-repetition progress endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.schemas import (
    OpeningCourseOut,
    OpeningCourseSummaryOut,
    OpeningProgressItemOut,
    OpeningProgressRequest,
    OpeningProgressUpdateOut,
)
from app.openings.courses import (
    CourseNotFoundError,
    get_course_by_id,
    list_opening_progress,
    load_all_courses,
    record_opening_progress,
)

router = APIRouter(prefix="/openings", tags=["openings"])


@router.get("/courses", response_model=list[OpeningCourseSummaryOut])
def get_opening_courses(
    drafts: bool = Query(default=False),
) -> list[OpeningCourseSummaryOut]:
    """List Academy courses (unvalidated courses hidden unless ?drafts=1)."""
    courses = load_all_courses(include_drafts=drafts)
    return [
        OpeningCourseSummaryOut(
            id=c.id,
            title=c.title,
            side=c.side,
            eco=c.eco,
            summary=c.summary,
            line_count=len(c.lines),
            trap_count=sum(1 for ln in c.lines if ln.kind == "trap"),
            reviewed=c.reviewed,
            validated=c.validated,
        )
        for c in courses
    ]


@router.get("/courses/{course_id}", response_model=OpeningCourseOut)
def get_opening_course_detail(course_id: str) -> OpeningCourseOut:
    """Return full lines, notes, ideas, and traps for one Academy course."""
    try:
        course = get_course_by_id(course_id)
    except CourseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return OpeningCourseOut.model_validate(course.model_dump())


@router.get("/progress", response_model=list[OpeningProgressItemOut])
def get_opening_progress_list(
    db: Session = Depends(get_db),
) -> list[OpeningProgressItemOut]:
    """Return Leitner spaced-repetition state per opening line."""
    return [OpeningProgressItemOut(**item) for item in list_opening_progress(db)]


@router.post("/progress", response_model=OpeningProgressUpdateOut)
def post_opening_progress(
    payload: OpeningProgressRequest,
    db: Session = Depends(get_db),
) -> OpeningProgressUpdateOut:
    """Record a drill recall result for an opening line and reschedule it."""
    data = record_opening_progress(db, line_id=payload.line_id, correct=payload.correct)
    return OpeningProgressUpdateOut(**data)
