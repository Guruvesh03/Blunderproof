"""Settings GET/PUT endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_db
from app.api.schemas import SettingsOut, SettingsUpdate
from app.core.config import Settings
from app.core.settings_store import read_runtime_settings, update_runtime_settings

router = APIRouter(tags=["settings"])


@router.get("/settings", response_model=SettingsOut)
def get_user_settings(
    db: Session = Depends(get_db),
    env_settings: Settings = Depends(get_app_settings),
) -> SettingsOut:
    """Return effective user settings."""
    current = read_runtime_settings(db, env_settings)
    return SettingsOut(
        username=current.username,
        recent_games_limit=current.recent_games_limit,
        time_class=current.time_class,
        my_rating_label=current.my_rating_label,
        drill_time_seconds=current.drill_time_seconds,
    )


@router.put("/settings", response_model=SettingsOut)
def put_user_settings(
    payload: SettingsUpdate,
    db: Session = Depends(get_db),
    env_settings: Settings = Depends(get_app_settings),
) -> SettingsOut:
    """Update persisted user settings."""
    updated = update_runtime_settings(
        db,
        env_settings,
        username=payload.username,
        recent_games_limit=payload.recent_games_limit,
        time_class=payload.time_class,
        my_rating_label=payload.my_rating_label,
        drill_time_seconds=payload.drill_time_seconds,
    )
    return SettingsOut(
        username=updated.username,
        recent_games_limit=updated.recent_games_limit,
        time_class=updated.time_class,
        my_rating_label=updated.my_rating_label,
        drill_time_seconds=updated.drill_time_seconds,
    )
