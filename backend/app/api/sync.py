"""Chess.com sync endpoint."""

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_chesscom_fetcher, get_db
from app.api.schemas import IngestResponse, SyncRequest
from app.core.config import Settings
from app.fetcher.chesscom import (
    ChessComError,
    ChessComFetcher,
    ChessComRateLimitError,
    ChessComUserNotFoundError,
)
from app.fetcher.service import sync_chesscom_account

router = APIRouter(tags=["sync"])


@router.post("/sync", response_model=IngestResponse)
def sync_games(
    payload: SyncRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    env_settings: Settings = Depends(get_app_settings),
    fetcher: ChessComFetcher = Depends(get_chesscom_fetcher),
) -> IngestResponse:
    """Fetch recent qualifying Chess.com games and store unseen games."""
    req = payload or SyncRequest()
    try:
        result = sync_chesscom_account(
            db,
            env_settings,
            fetcher,
            limit=req.limit,
            time_class=req.time_class,
        )
    except ChessComUserNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ChessComRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except ChessComError as exc:
        msg = str(exc)
        code = (
            status.HTTP_400_BAD_REQUEST
            if "not configured" in msg.lower()
            else status.HTTP_502_BAD_GATEWAY
        )
        raise HTTPException(status_code=code, detail=msg) from exc

    return IngestResponse(
        imported=result.imported,
        duplicates=result.duplicates,
        skipped=result.skipped,
        skipped_reasons=result.skipped_reasons,
        game_ids=result.game_ids,
    )
