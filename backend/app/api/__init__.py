"""Top-level /api router registration."""

from fastapi import APIRouter

from app.api import (
    analysis,
    drills,
    explain,
    games,
    health,
    openings,
    practice,
    settings,
    stats,
    sync,
)

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(settings.router)
api_router.include_router(sync.router)
api_router.include_router(games.router)
api_router.include_router(analysis.router)
api_router.include_router(stats.router)
api_router.include_router(explain.router)
api_router.include_router(drills.router)
api_router.include_router(openings.router)
api_router.include_router(practice.router)
