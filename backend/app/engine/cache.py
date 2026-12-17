"""Position evaluation cache backed by the positions(fen, depth) table."""

import json
import logging

import chess
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Position
from app.engine.base import EvalLine, Evaluator

logger = logging.getLogger(__name__)


def evaluate_with_cache(
    db: Session,
    evaluator: Evaluator,
    fen: str,
    *,
    depth: int = 14,
    multipv: int = 3,
) -> list[EvalLine]:
    """Return cached multi-PV lines for (fen, depth) or compute, store, and return them."""
    board = chess.Board(fen)
    legal_count = board.legal_moves.count()
    required_lines = 1 if legal_count == 0 else max(1, min(multipv, legal_count))

    cached = db.get(Position, (fen, depth))
    if cached is not None:
        raw_list = json.loads(cached.multipv_json)
        cached_lines = [EvalLine.from_dict(item) for item in raw_list]
        if len(cached_lines) >= required_lines:
            return cached_lines[:multipv]

    lines = evaluator.evaluate(fen, depth=depth, multipv=multipv)
    payload = json.dumps([ln.to_dict() for ln in lines])

    if cached is not None:
        cached.multipv_json = payload
        db.commit()
    else:
        try:
            with db.begin_nested():
                db.add(Position(fen=fen, depth=depth, multipv_json=payload))
                db.flush()
            db.commit()
        except IntegrityError:
            existing = db.get(Position, (fen, depth))
            if existing is not None:
                existing.multipv_json = payload
                db.commit()

    return lines
