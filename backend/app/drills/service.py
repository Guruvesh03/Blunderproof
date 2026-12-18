"""Drill generation, Leitner spaced-repetition queue, and depth-12 answer grading."""

from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
import json
from typing import Any

import chess
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.classify import eval_to_mover_win_pct
from app.analysis.service import _best_pv_from_move, store_precomputed_position
from app.core.config import Settings, get_settings
from app.core.settings_store import read_runtime_settings
from app.db.models import Drill, DrillReview, Explanation, Game, Move, Position
from app.engine.base import EvalLine, Evaluator
from app.engine.cache import evaluate_with_cache
from app.engine.stockfish import StockfishNotConfiguredError

LEITNER_INTERVAL_DAYS: tuple[int, ...] = (0, 1, 3, 7, 14, 30)
MAX_LEITNER_BOX: int = len(LEITNER_INTERVAL_DAYS) - 1
DRILL_EVAL_DEPTH: int = 12
ACCEPTED_WIN_PCT_LOSS: float = 5.0


class DrillNotFoundError(Exception):
    """Raised when a drill ID does not exist."""


class IllegalDrillMoveError(Exception):
    """Raised when a submitted drill answer move is invalid or illegal."""


def _utc_now(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_next_leitner_state(
    current_box: int,
    *,
    is_correct: bool,
    within_time: bool,
    now: datetime | None = None,
) -> tuple[int, datetime, str]:
    """Compute (new_box, due_at, verdict) under Leitner intervals [0, 1, 3, 7, 14, 30]."""
    ts = _utc_now(now)
    bounded_box = max(0, min(MAX_LEITNER_BOX, current_box))

    if not is_correct:
        new_box = 1
        verdict = "wrong"
    elif within_time:
        new_box = min(MAX_LEITNER_BOX, bounded_box + 1)
        verdict = "correct"
    else:
        new_box = bounded_box
        verdict = "slow"

    interval_days = LEITNER_INTERVAL_DAYS[new_box]
    due_at = ts + timedelta(days=interval_days)
    return new_box, due_at, verdict


def _cached_top_lines(db: Session, fen: str) -> list[dict[str, Any]]:
    rows = list(
        db.scalars(
            select(Position).where(Position.fen == fen).order_by(Position.depth.desc())
        ).all()
    )
    if not rows:
        return []
    try:
        parsed = json.loads(rows[0].multipv_json)
        if isinstance(parsed, list):
            return [item for item in parsed if isinstance(item, dict)]
    except (json.JSONDecodeError, TypeError):
        pass
    return []


def _parse_best_line(move: Move) -> list[str]:
    """Extract PV UCI moves from Move.best_line_json, supporting dict or flat-list JSON."""
    if not move.best_line_json:
        return [move.best_uci] if move.best_uci else []
    try:
        parsed = json.loads(move.best_line_json)
        if isinstance(parsed, list) and parsed:
            if isinstance(parsed[0], dict):
                return _best_pv_from_move(move)
            return [str(u) for u in parsed if isinstance(u, str) and u]
    except (json.JSONDecodeError, TypeError):
        pass
    return [move.best_uci] if move.best_uci else []


def generate_drills(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Create drills + review rows for MY analyzed mistakes, blunders, and missed wins."""
    ts = _utc_now(now)
    existing_fens = set(db.scalars(select(Drill.fen)).all())

    rows = db.execute(
        select(Move, Game)
        .join(Game, Move.game_id == Game.id)
        .where(
            Game.analysis_status == "done",
            Game.my_color.is_not(None),
            Move.color == Game.my_color,
            Move.best_uci.is_not(None),
            (Move.classification.in_(["mistake", "blunder"]) | Move.missed_win.is_(True)),
        )
        .order_by(Game.played_at.desc().nulls_last(), Game.id.desc(), Move.ply.asc())
    ).all()

    created = 0
    skipped_duplicates = 0

    for move, game in rows:
        if move.fen_before in existing_fens:
            skipped_duplicates += 1
            continue

        best_line = _parse_best_line(move)
        top_lines = _cached_top_lines(db, move.fen_before)
        if not top_lines and move.best_uci:
            top_lines = [
                {
                    "move_uci": move.best_uci,
                    "cp": move.eval_before_cp,
                    "mate": move.mate_before,
                    "pv": best_line,
                }
            ]

        solution_payload = {
            "best_uci": move.best_uci,
            "best_san": move.best_san,
            "best_line": best_line,
            "top_lines": top_lines,
            "eval_before_cp": move.eval_before_cp,
            "mate_before": move.mate_before,
            "win_pct_before": move.win_pct_before,
            "played_uci": move.uci,
            "played_san": move.san,
            "classification": move.classification,
            "missed_win": bool(move.missed_win),
        }

        drill = Drill(
            game_id=game.id,
            ply=move.ply,
            fen=move.fen_before,
            side_to_move=move.color,
            solution_json=json.dumps(solution_payload),
            category=move.blunder_category or "other",
            created_at=ts,
        )
        db.add(drill)
        db.flush()

        review = DrillReview(
            drill_id=drill.id,
            due_at=ts,
            box=0,
            last_result=None,
            last_time_ms=None,
            attempts=0,
            successes=0,
        )
        db.add(review)
        existing_fens.add(move.fen_before)
        created += 1

    db.commit()
    total_drills = len(existing_fens)
    return {
        "created": created,
        "skipped_duplicates": skipped_duplicates,
        "total_drills": total_drills,
    }


def _previous_move_for_drill(db: Session, game_id: int, ply: int) -> Move | None:
    if ply <= 1:
        return None
    return db.scalar(
        select(Move).where(Move.game_id == game_id, Move.ply == ply - 1)
    )


def _source_move_for_drill(db: Session, game_id: int, ply: int) -> Move | None:
    return db.scalar(
        select(Move).where(Move.game_id == game_id, Move.ply == ply)
    )


def _coach_note_for_move(db: Session, game_id: int, ply: int) -> dict[str, Any] | None:
    row = db.scalar(
        select(Explanation)
        .where(
            Explanation.game_id == game_id,
            Explanation.ply == ply,
            Explanation.kind == "move",
        )
        .order_by(Explanation.id.desc())
    )
    if row is None:
        return None
    try:
        parsed = json.loads(row.text)
    except (json.JSONDecodeError, TypeError):
        return None
    return {
        "explanation": str(parsed.get("explanation") or ""),
        "lesson": str(parsed.get("lesson") or ""),
        "pattern": str(parsed.get("pattern") or ""),
        "provider": row.provider,
        "model": row.model,
    }


def get_next_drill(
    db: Session,
    *,
    category: str | None = None,
    exclude_ids: Sequence[int] = (),
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return the next due drill (falling back to new drills) plus category/due counts."""
    ts = _utc_now(now)
    cat_filter = category.strip() if category else None
    if cat_filter == "all" or cat_filter == "":
        cat_filter = None

    all_rows = db.execute(
        select(Drill, DrillReview, Game)
        .join(DrillReview, DrillReview.drill_id == Drill.id)
        .join(Game, Game.id == Drill.game_id)
    ).all()

    cat_map: dict[str, dict[str, int]] = {}
    filtered_due_reviewed: list[tuple[Drill, DrillReview, Game]] = []
    filtered_new: list[tuple[Drill, DrillReview, Game]] = []
    filtered_future_due: list[datetime] = []
    total_count = 0
    due_count = 0
    new_count = 0

    excluded = set(exclude_ids)

    for drill, review, game in all_rows:
        cat_key = drill.category or "other"
        entry = cat_map.setdefault(cat_key, {"category": cat_key, "total": 0, "due": 0})  # type: ignore[arg-type]
        entry["total"] += 1
        review_due = _as_utc(review.due_at) or ts
        is_due = review_due <= ts
        if is_due:
            entry["due"] += 1

        if cat_filter is not None and cat_key != cat_filter:
            continue

        total_count += 1
        if is_due:
            due_count += 1
        if review.attempts == 0:
            new_count += 1

        if drill.id in excluded:
            continue

        if review.attempts > 0:
            if is_due:
                filtered_due_reviewed.append((drill, review, game))
            else:
                filtered_future_due.append(review_due)
        else:
            filtered_new.append((drill, review, game))

    filtered_due_reviewed.sort(
        key=lambda item: (_as_utc(item[1].due_at) or ts, item[1].box, item[0].id)
    )
    filtered_new.sort(
        key=lambda item: (
            -(item[2].played_at.timestamp() if item[2].played_at else 0.0),
            item[0].id,
        )
    )

    chosen: tuple[Drill, DrillReview, Game] | None = None
    if filtered_due_reviewed:
        chosen = filtered_due_reviewed[0]
    elif filtered_new:
        chosen = filtered_new[0]

    drill_out: dict[str, Any] | None = None
    if chosen is not None:
        drill, review, game = chosen
        src_move = _source_move_for_drill(db, drill.game_id, drill.ply)
        prev_move = _previous_move_for_drill(db, drill.game_id, drill.ply)
        drill_out = {
            "id": drill.id,
            "game_id": drill.game_id,
            "ply": drill.ply,
            "move_number": (drill.ply + 1) // 2,
            "fen": drill.fen,
            "side_to_move": drill.side_to_move,
            "category": drill.category or "other",
            "box": review.box,
            "due_at": (_as_utc(review.due_at) or ts).isoformat(),
            "attempts": review.attempts,
            "successes": review.successes,
            "last_result": review.last_result,
            "last_time_ms": review.last_time_ms,
            "opening_name": game.opening_name,
            "opponent_username": game.opponent_username,
            "played_at": game.played_at.isoformat() if game.played_at else None,
            "played_san": src_move.san if src_move else None,
            "previous_move_uci": prev_move.uci if prev_move else None,
            "previous_move_san": prev_move.san if prev_move else None,
        }

    categories_list = sorted(
        cat_map.values(),
        key=lambda c: (-int(c["due"]), -int(c["total"]), str(c["category"])),
    )
    next_due_at = (
        min(filtered_future_due).isoformat()
        if drill_out is None and filtered_future_due
        else None
    )

    return {
        "drill": drill_out,
        "due_count": due_count,
        "new_count": new_count,
        "total_count": total_count,
        "total_all_count": len(all_rows),
        "next_due_at": next_due_at,
        "categories": categories_list,
    }


def _evaluate_resulting_win_pct(
    db: Session,
    evaluator: Evaluator,
    fen_after: str,
    *,
    mover_color: str,
    depth: int = DRILL_EVAL_DEPTH,
) -> float:
    board_after = chess.Board(fen_after)
    lines = evaluate_with_cache(db, evaluator, fen_after, depth=depth, multipv=1)
    if not lines:
        return 50.0
    top = lines[0]
    return eval_to_mover_win_pct(
        top.cp,
        top.mate,
        mover_color=mover_color,
        turn_after_is_white=(board_after.turn == chess.WHITE),
    )


def submit_drill_answer(
    db: Session,
    evaluator: Evaluator,
    *,
    drill_id: int,
    move_uci: str,
    time_ms: int,
    time_limit_ms: int | None = None,
    precomputed_evals: list[tuple[str, int, list[EvalLine]]] | None = None,
    env_settings: Settings | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Validate legality, evaluate at depth 12, update Leitner review, and return verdict."""
    ts = _utc_now(now)
    row = db.execute(
        select(Drill, DrillReview)
        .join(DrillReview, DrillReview.drill_id == Drill.id)
        .where(Drill.id == drill_id)
    ).first()
    if row is None:
        raise DrillNotFoundError(f"Drill {drill_id} not found.")
    drill, review = row

    board = chess.Board(drill.fen)
    normalized_uci = move_uci.strip().lower()
    try:
        played_move = chess.Move.from_uci(normalized_uci)
    except ValueError as exc:
        raise IllegalDrillMoveError(f"Invalid UCI move '{move_uci}'.") from exc

    if played_move not in board.legal_moves:
        raise IllegalDrillMoveError(
            f"Move '{move_uci}' is not legal in drill position {drill.id}."
        )

    played_san = board.san(played_move)
    board_after = board.copy()
    board_after.push(played_move)
    played_after_fen = board_after.fen()

    solution: dict[str, Any] = {}
    try:
        parsed_solution = json.loads(drill.solution_json)
        if isinstance(parsed_solution, dict):
            solution = parsed_solution
    except (json.JSONDecodeError, TypeError):
        solution = {}

    best_uci = str(solution.get("best_uci") or "")
    best_san = str(solution.get("best_san") or "") or None
    best_line = [str(u) for u in (solution.get("best_line") or []) if u]
    if best_uci and not best_line:
        best_line = [best_uci]

    if precomputed_evals:
        for eval_fen, eval_depth, eval_lines in precomputed_evals:
            store_precomputed_position(db, eval_fen, eval_depth, eval_lines)
        db.flush()

    # Always evaluate the played resulting position at depth 12 through positions cache.
    played_win_pct = _evaluate_resulting_win_pct(
        db, evaluator, played_after_fen, mover_color=drill.side_to_move
    )

    best_win_pct: float | None = None
    if best_uci:
        try:
            best_move = chess.Move.from_uci(best_uci)
            if best_move in board.legal_moves:
                best_board_after = board.copy()
                best_board_after.push(best_move)
                best_win_pct = _evaluate_resulting_win_pct(
                    db,
                    evaluator,
                    best_board_after.fen(),
                    mover_color=drill.side_to_move,
                )
        except (ValueError, StockfishNotConfiguredError):
            best_win_pct = None

    if best_win_pct is None:
        raw_before = solution.get("win_pct_before")
        best_win_pct = float(raw_before) if raw_before is not None else played_win_pct

    win_pct_loss = (
        0.0
        if best_uci and played_move.uci() == best_uci
        else max(0.0, best_win_pct - played_win_pct)
    )
    is_correct = win_pct_loss < ACCEPTED_WIN_PCT_LOSS

    if time_limit_ms is None:
        runtime = read_runtime_settings(db, env_settings or get_settings())
        effective_limit_ms = (
            runtime.drill_time_seconds * 1000 if runtime.drill_time_seconds > 0 else 0
        )
    else:
        effective_limit_ms = max(0, int(time_limit_ms))

    within_time = True if effective_limit_ms <= 0 else time_ms <= effective_limit_ms

    new_box, next_due_at, verdict = compute_next_leitner_state(
        review.box, is_correct=is_correct, within_time=within_time, now=ts
    )
    review.box = new_box
    review.due_at = next_due_at
    review.attempts += 1
    if is_correct:
        review.successes += 1
    review.last_result = verdict
    review.last_time_ms = time_ms
    db.commit()

    src_move = _source_move_for_drill(db, drill.game_id, drill.ply)
    coach_note = _coach_note_for_move(db, drill.game_id, drill.ply)

    return {
        "drill_id": drill.id,
        "game_id": drill.game_id,
        "ply": drill.ply,
        "move_number": (drill.ply + 1) // 2,
        "accepted": is_correct,
        "within_time": within_time,
        "verdict": verdict,
        "played_uci": played_move.uci(),
        "played_san": played_san,
        "played_in_game_san": src_move.san if src_move else solution.get("played_san"),
        "best_uci": best_uci or None,
        "best_san": best_san,
        "best_line": best_line,
        "win_pct_loss": round(win_pct_loss, 2),
        "played_win_pct": round(played_win_pct, 2),
        "best_win_pct": round(best_win_pct, 2),
        "new_box": new_box,
        "interval_days": LEITNER_INTERVAL_DAYS[new_box],
        "next_due_at": next_due_at.isoformat(),
        "time_ms": time_ms,
        "category": drill.category or "other",
        "template_text": src_move.template_text if src_move else None,
        "coach_explanation": coach_note,
    }
