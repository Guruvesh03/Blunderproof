"""Persistent runtime settings backed by the SQLite settings table and env defaults."""

from dataclasses import dataclass
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Setting
from app.engine.base import (
    DIFFICULTY_PROFILES,
    resolve_difficulty,
    validate_custom_elo,
)

VALID_PREFERRED_STYLES = ("none", "solid", "balanced", "sharp")
VALID_THEORY_TOLERANCES = ("low", "medium", "high")
_UNSET = object()


@dataclass(slots=True)
class RuntimeSettings:
    """User-editable application settings with environment fallbacks."""

    username: str
    recent_games_limit: int
    time_class: str
    my_rating_label: str
    drill_time_seconds: int
    preferred_style: str = "none"
    theory_tolerance: str = "medium"
    default_practice_difficulty: str = "club"
    default_practice_elo: int | None = None


def rating_band_from_label(label: str | None) -> str:
    """Map user's rating label (e.g. 'Blitz 1450') to beginner|intermediate|advanced."""
    text = (label or "").strip()
    if not text:
        return "intermediate"
    match = re.search(r"\b(\d{3,4})\b", text)
    if not match:
        lower = text.lower()
        if "beginner" in lower or "novice" in lower:
            return "beginner"
        if "advanced" in lower or "expert" in lower or "master" in lower:
            return "advanced"
        return "intermediate"
    rating = int(match.group(1))
    if rating < 1000:
        return "beginner"
    if rating <= 1600:
        return "intermediate"
    return "advanced"


def _normalize_style(raw: str | None) -> str:
    cleaned = (raw or "").strip().lower()
    if cleaned in ("", "no preference", "no_preference", "any"):
        return "none"
    if cleaned in VALID_PREFERRED_STYLES:
        return cleaned
    return "none"


def _normalize_theory(raw: str | None) -> str:
    cleaned = (raw or "").strip().lower()
    if cleaned in VALID_THEORY_TOLERANCES:
        return cleaned
    return "medium"


def _get_kv_map(db: Session) -> dict[str, str]:
    rows = db.scalars(select(Setting)).all()
    return {row.key: row.value for row in rows}


def read_runtime_settings(db: Session, env_settings: Settings) -> RuntimeSettings:
    """Read runtime settings from DB, falling back to environment defaults."""
    kv = _get_kv_map(db)

    username = kv.get("username", env_settings.chesscom_username).strip()

    raw_limit = kv.get("recent_games_limit")
    if raw_limit is not None and raw_limit.isdigit() and int(raw_limit) >= 1:
        limit = int(raw_limit)
    else:
        limit = env_settings.recent_games_limit

    time_class = kv.get("time_class", "blitz").strip() or "blitz"
    my_rating_label = kv.get("my_rating_label", "").strip()

    raw_drill_time = kv.get("drill_time_seconds")
    if raw_drill_time is not None and raw_drill_time.isdigit() and int(raw_drill_time) >= 0:
        drill_time_seconds = int(raw_drill_time)
    else:
        drill_time_seconds = 10

    preferred_style = _normalize_style(kv.get("preferred_style"))
    theory_tolerance = _normalize_theory(kv.get("theory_tolerance"))

    raw_diff = (kv.get("default_practice_difficulty") or "club").strip().lower()
    default_practice_difficulty = raw_diff if raw_diff in DIFFICULTY_PROFILES else "club"

    raw_elo = (kv.get("default_practice_elo") or "").strip()
    default_practice_elo: int | None = None
    if raw_elo.isdigit():
        try:
            default_practice_elo = validate_custom_elo(int(raw_elo))
        except ValueError:
            default_practice_elo = None

    return RuntimeSettings(
        username=username,
        recent_games_limit=limit,
        time_class=time_class,
        my_rating_label=my_rating_label,
        drill_time_seconds=drill_time_seconds,
        preferred_style=preferred_style,
        theory_tolerance=theory_tolerance,
        default_practice_difficulty=default_practice_difficulty,
        default_practice_elo=default_practice_elo,
    )


def upsert_setting(db: Session, key: str, value: str) -> None:
    """Insert or update a single setting key/value pair."""
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value


def update_runtime_settings(
    db: Session,
    env_settings: Settings,
    *,
    username: str | None = None,
    recent_games_limit: int | None = None,
    time_class: str | None = None,
    my_rating_label: str | None = None,
    drill_time_seconds: int | None = None,
    preferred_style: str | None = None,
    theory_tolerance: str | None = None,
    default_practice_difficulty: str | None = None,
    default_practice_elo: int | None | object = _UNSET,
) -> RuntimeSettings:
    """Persist provided settings fields to the database and return the full view."""
    if username is not None:
        upsert_setting(db, "username", username.strip())
    if recent_games_limit is not None:
        upsert_setting(db, "recent_games_limit", str(recent_games_limit))
    if time_class is not None:
        upsert_setting(db, "time_class", time_class.strip().lower() or "blitz")
    if my_rating_label is not None:
        upsert_setting(db, "my_rating_label", my_rating_label.strip())
    if drill_time_seconds is not None:
        upsert_setting(db, "drill_time_seconds", str(max(0, int(drill_time_seconds))))
    if preferred_style is not None:
        upsert_setting(db, "preferred_style", _normalize_style(preferred_style))
    if theory_tolerance is not None:
        upsert_setting(db, "theory_tolerance", _normalize_theory(theory_tolerance))
    if default_practice_difficulty is not None:
        resolved = resolve_difficulty(default_practice_difficulty)
        upsert_setting(db, "default_practice_difficulty", resolved.id)
    if default_practice_elo is not _UNSET:
        if default_practice_elo is None:
            upsert_setting(db, "default_practice_elo", "")
        else:
            validated_elo = validate_custom_elo(int(default_practice_elo))  # type: ignore[arg-type]
            upsert_setting(db, "default_practice_elo", str(validated_elo))

    db.commit()
    return read_runtime_settings(db, env_settings)
