"""Opening Academy course loader, course lookup, and Leitner progress tracking."""

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import PROJECT_ROOT
from app.db.models import OpeningProgress
from app.drills.service import LEITNER_INTERVAL_DAYS, compute_next_leitner_state
from app.openings.schema import OpeningCourse, validate_course_legality

logger = logging.getLogger(__name__)


class CourseLoadError(Exception):
    """Raised when an opening course JSON fails schema or legality validation."""


class CourseNotFoundError(Exception):
    """Raised when a requested course ID is not present."""


def _default_courses_dir() -> Path:
    return PROJECT_ROOT / "data" / "openings"


def load_course_file(path: Path) -> OpeningCourse:
    """Load, schema-validate, and move-validate a single course JSON file."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        course = OpeningCourse.model_validate(raw)
    except Exception as exc:
        raise CourseLoadError(f"Invalid course JSON in {path.name}: {exc}") from exc

    errors = validate_course_legality(course)
    if errors:
        raise CourseLoadError("; ".join(errors))

    return course


def load_all_courses(
    courses_dir: Path | None = None,
    *,
    include_drafts: bool = False,
) -> list[OpeningCourse]:
    """Load all legal course JSON files from data/openings/, filtering unvalidated drafts."""
    target = courses_dir or _default_courses_dir()
    if not target.exists():
        return []

    courses: list[OpeningCourse] = []
    for json_path in sorted(target.glob("*.json")):
        if not include_drafts:
            try:
                raw_meta = json.loads(json_path.read_text(encoding="utf-8"))
                if not isinstance(raw_meta, dict) or not raw_meta.get("validated", False):
                    continue
            except Exception:
                continue
        course = load_course_file(json_path)
        if not include_drafts and not course.validated:
            continue
        courses.append(course)

    courses.sort(key=lambda c: (0 if c.side == "white" else 1, c.title.lower()))
    return courses


def get_course_by_id(
    course_id: str,
    courses_dir: Path | None = None,
) -> OpeningCourse:
    """Find and return a validated/legal course by ID regardless of draft filter."""
    for course in load_all_courses(courses_dir=courses_dir, include_drafts=True):
        if course.id == course_id:
            return course
    raise CourseNotFoundError(f"Opening course '{course_id}' not found.")


def match_course_for_opening(
    courses: list[OpeningCourse],
    *,
    side: str,
    family: str,
    eco: str | None,
    family_id: str | None = None,
) -> str | None:
    """Return a matching Academy course id for a (side, opening family, eco) pair if any."""
    if family_id:
        for course in courses:
            if course.family_id == family_id:
                return course.id

    fam_lower = family.lower()
    eco_upper = (eco or "").strip().upper()
    for course in courses:
        title_lower = course.title.lower()
        # Match by opening family keyword or ECO prefix (also match two-sided Fried Liver to Two Knights / Fried Liver).
        family_match = fam_lower != "unknown" and (
            fam_lower in title_lower
            or any(token in title_lower for token in fam_lower.split() if len(token) >= 5)
        )
        eco_match = bool(eco_upper and eco_upper in {code.upper() for code in course.eco})
        if course.side == side and (family_match or eco_match):
            return course.id
    return None


def map_courses_by_family_id(
    courses: list[OpeningCourse],
) -> dict[str, list[OpeningCourse]]:
    """Group courses keyed by their explicit family_id."""
    by_family: dict[str, list[OpeningCourse]] = {}
    for course in courses:
        if course.family_id:
            by_family.setdefault(course.family_id, []).append(course)
    return by_family


def list_opening_progress(db: Session) -> list[dict[str, Any]]:
    """Return all Leitner progress records for opening lines."""
    rows = list(
        db.scalars(select(OpeningProgress).order_by(OpeningProgress.line_id.asc())).all()
    )
    return [
        {
            "line_id": row.line_id,
            "due_at": row.due_at.replace(tzinfo=timezone.utc).isoformat()
            if row.due_at.tzinfo is None
            else row.due_at.astimezone(timezone.utc).isoformat(),
            "box": row.box,
            "attempts": row.attempts,
            "successes": row.successes,
        }
        for row in rows
    ]


def record_opening_progress(
    db: Session,
    *,
    line_id: str,
    correct: bool,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Update or insert Leitner progress for an opening line using drill box intervals."""
    ts = now or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    row = db.get(OpeningProgress, line_id)
    current_box = row.box if row is not None else 0
    new_box, due_at, verdict = compute_next_leitner_state(
        current_box, is_correct=correct, within_time=True, now=ts
    )

    if row is None:
        row = OpeningProgress(
            line_id=line_id,
            due_at=due_at,
            box=new_box,
            attempts=1,
            successes=1 if correct else 0,
        )
        db.add(row)
    else:
        row.due_at = due_at
        row.box = new_box
        row.attempts += 1
        if correct:
            row.successes += 1

    db.commit()
    return {
        "line_id": row.line_id,
        "due_at": due_at.isoformat(),
        "box": row.box,
        "interval_days": LEITNER_INTERVAL_DAYS[row.box],
        "attempts": row.attempts,
        "successes": row.successes,
        "verdict": verdict,
    }
