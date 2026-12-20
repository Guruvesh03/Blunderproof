"""Settings GET/PUT endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_db
from app.api.schemas import SettingsOut, SettingsUpdate
from app.core.config import Settings
from app.core.settings_store import (
    _UNSET,
    rating_band_from_label,
    read_runtime_settings,
    update_runtime_settings,
)

router = APIRouter(tags=["settings"])


def _to_settings_out(current) -> SettingsOut:
    return SettingsOut(
        username=current.username,
        recent_games_limit=current.recent_games_limit,
        time_class=current.time_class,
        my_rating_label=current.my_rating_label,
        drill_time_seconds=current.drill_time_seconds,
        preferred_style=current.preferred_style,
        theory_tolerance=current.theory_tolerance,
        rating_band=rating_band_from_label(current.my_rating_label),
        default_practice_difficulty=current.default_practice_difficulty,
        default_practice_elo=current.default_practice_elo,
    )


@router.get("/settings", response_model=SettingsOut)
def get_user_settings(
    db: Session = Depends(get_db),
    env_settings: Settings = Depends(get_app_settings),
) -> SettingsOut:
    """Return effective user settings."""
    return _to_settings_out(read_runtime_settings(db, env_settings))


@router.put("/settings", response_model=SettingsOut)
def put_user_settings(
    payload: SettingsUpdate,
    db: Session = Depends(get_db),
    env_settings: Settings = Depends(get_app_settings),
) -> SettingsOut:
    """Update persisted user settings."""
    elo_arg = (
        payload.default_practice_elo
        if "default_practice_elo" in payload.model_fields_set
        else _UNSET
    )
    try:
        updated = update_runtime_settings(
            db,
            env_settings,
            username=payload.username,
            recent_games_limit=payload.recent_games_limit,
            time_class=payload.time_class,
            my_rating_label=payload.my_rating_label,
            drill_time_seconds=payload.drill_time_seconds,
            preferred_style=payload.preferred_style,
            theory_tolerance=payload.theory_tolerance,
            default_practice_difficulty=payload.default_practice_difficulty,
            default_practice_elo=elo_arg,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _to_settings_out(updated)
