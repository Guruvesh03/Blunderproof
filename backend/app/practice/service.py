"""Opening Practice Engine: variation trees, exact forced moves, Stockfish transition, reports, and recommendations."""

from __future__ import annotations

import json
import logging
import secrets
from typing import Any

import chess
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analysis.classify import classify_move, eval_to_mover_win_pct
from app.core.config import Settings
from app.db.models import OpeningProgress, OpeningsCatalog, PracticeSession, utc_now
from app.engine.base import (
    DIFFICULTY_PROFILES,
    Evaluator,
    resolve_difficulty,
    resolve_strength_label,
    validate_custom_elo,
)
from app.engine.cache import evaluate_with_cache
from app.engine.stockfish import StockfishError
from app.openings.courses import load_all_courses, map_courses_by_family_id
from app.openings.fit import score_all_catalog_entries
from app.openings.tree import build_family_tree, line_id_hash

logger = logging.getLogger(__name__)

VALID_USER_SIDES = ("white", "black", "random")
VALID_MODES = ("guided", "challenge")
VALID_VARIATION_MODES = ("specific", "random", "all")


class PracticeStateConflictError(Exception):
    """Raised when a stale state version or invalid phase transition is requested."""


class PracticeValidationError(Exception):
    """Raised when illegal moves, missing openings, or invalid options are supplied."""


def _validate_and_replay_san_line(sans: list[str]) -> tuple[list[str], str]:
    """Validate every SAN move from STARTING_FEN using python-chess and return canonical SANs + FEN."""
    board = chess.Board()
    canonical: list[str] = []
    for idx, raw in enumerate(sans, start=1):
        try:
            mv = board.parse_san(raw)
        except ValueError as exc:
            raise PracticeValidationError(
                f"Opening line contains illegal move '{raw}' at ply {idx}: {exc}"
            ) from exc
        canonical.append(board.san(mv))
        board.push(mv)
    return canonical, board.fen()


def _format_moves_pgn(sans: list[str]) -> str:
    parts: list[str] = []
    for idx, san in enumerate(sans):
        if idx % 2 == 0:
            parts.append(f"{idx // 2 + 1}. {san}")
        else:
            parts.append(san)
    return " ".join(parts)


def list_family_variations(db: Session, family_id: str) -> list[dict[str, Any]]:
    """Extract, deduplicate, and python-chess validate all variations for an opening catalog family."""
    entry = db.get(OpeningsCatalog, family_id)
    if entry is None:
        raise LookupError(f"Opening catalog family '{family_id}' not found.")

    tree_data = build_family_tree(db, family_id)
    courses_by_family = map_courses_by_family_id(load_all_courses(include_drafts=False))
    linked_courses = courses_by_family.get(family_id, [])

    progress_rows = {
        p.line_id: p
        for p in db.scalars(select(OpeningProgress)).all()
    }

    variations_by_id: dict[str, dict[str, Any]] = {}

    def _walk(node: dict[str, Any], depth: int) -> None:
        children = node.get("children") or []
        is_branch_or_named = (
            len(children) == 0
            or len(children) > 1
            or bool(node.get("eco_code"))
        )
        if is_branch_or_named:
            # tree.py already validated and canonicalized node["moves"] & node["fen"] via python-chess
            canonical_sans = list(node["moves"])
            final_fen = str(node["fen"])
            vid = node["id"]
            label = node.get("eco_name") or f"{entry.name}: {_format_moves_pgn(canonical_sans)}"
            prog = progress_rows.get(vid)
            variations_by_id[vid] = {
                "id": vid,
                "name": label,
                "eco_code": node.get("eco_code"),
                "moves": canonical_sans,
                "pgn": _format_moves_pgn(canonical_sans),
                "ply_count": len(canonical_sans),
                "final_fen": final_fen,
                "line_count": int(node.get("line_count") or 1),
                "source": "eco_tree",
                "notes": [],
                "leitner_box": prog.box if prog else 0,
            }
        for child in children:
            _walk(child, depth + 1)

    for root in tree_data["roots"]:
        _walk(root, 1)

    # Merge notes / curated variations from linked validated full courses cleanly
    for course in linked_courses:
        for line in course.lines:
            try:
                canonical_sans, final_fen = _validate_and_replay_san_line(line.moves)
            except PracticeValidationError:
                continue
            vid = line_id_hash(canonical_sans)
            existing = variations_by_id.get(vid)
            notes = [{"ply": n.ply, "text": n.text} for n in line.notes]
            if existing is not None:
                existing["name"] = line.name
                existing["notes"] = notes
                existing["source"] = "course"
            else:
                prog = progress_rows.get(vid)
                variations_by_id[vid] = {
                    "id": vid,
                    "name": line.name,
                    "eco_code": course.eco[0] if course.eco else None,
                    "moves": canonical_sans,
                    "pgn": _format_moves_pgn(canonical_sans),
                    "ply_count": len(canonical_sans),
                    "final_fen": final_fen,
                    "line_count": 1,
                    "source": "course",
                    "notes": notes,
                    "leitner_box": prog.box if prog else 0,
                }

    items = list(variations_by_id.values())
    items.sort(
        key=lambda v: (
            0 if v["source"] == "course" else 1,
            -v["line_count"],
            v["ply_count"],
            v["name"],
        )
    )
    return items


def _board_terminal_outcome(board: chess.Board, user_side: str) -> tuple[str, str] | None:
    """Return (user_result, termination) if the board is strictly game over."""
    if board.is_checkmate():
        winner_is_white = not board.turn
        user_is_white = user_side == "white"
        return ("win" if winner_is_white == user_is_white else "loss", "checkmate")
    if board.is_stalemate():
        return ("draw", "stalemate")
    if board.is_insufficient_material():
        return ("draw", "insufficient_material")
    if board.is_fivefold_repetition():
        return ("draw", "threefold_repetition")
    if board.is_seventyfive_moves():
        return ("draw", "fifty_move_rule")
    return None


def _side_to_move(board: chess.Board) -> str:
    return "white" if board.turn == chess.WHITE else "black"


def _board_from_moves(
    moves_list: list[dict[str, Any]],
    fallback_fen: str = chess.STARTING_FEN,
) -> chess.Board:
    """Reconstruct a chess.Board preserving full move_stack and repetition history."""
    if not moves_list:
        return chess.Board(fallback_fen)
    board = chess.Board()
    for mv_rec in moves_list:
        uci = mv_rec.get("uci")
        if not uci:
            return chess.Board(fallback_fen)
        try:
            board.push_uci(str(uci))
        except ValueError:
            return chess.Board(fallback_fen)
    return board


def _advance_forced_opening_if_computer_turn(
    session: PracticeSession,
    board: chess.Board,
    moves_list: list[dict[str, Any]],
    opening_moves: list[str],
) -> bool:
    """Push exact forced opening move(s) when it is computer's turn inside the variation.

    Returns True if the opening was completed during this advancement.
    """
    user_color = chess.WHITE if session.user_side == "white" else chess.BLACK
    just_completed = False

    while (
        not board.is_game_over(claim_draw=False)
        and session.opening_ply_index < len(opening_moves)
        and board.turn != user_color
    ):
        expected_san = opening_moves[session.opening_ply_index]
        try:
            mv = board.parse_san(expected_san)
        except ValueError as exc:
            raise PracticeValidationError(
                f"Configured opening sequence became illegal at ply {session.opening_ply_index + 1} "
                f"('{expected_san}'): {exc}"
            ) from exc

        fen_before = board.fen()
        san_norm = board.san(mv)
        color_str = _side_to_move(board)
        board.push(mv)
        moves_list.append(
            {
                "ply": len(moves_list) + 1,
                "san": san_norm,
                "uci": mv.uci(),
                "fen_before": fen_before,
                "fen_after": board.fen(),
                "color": color_str,
                "source": "opening_forced",
                "expected_san": san_norm,
                "is_opening_move": True,
            }
        )
        session.opening_ply_index += 1

    if not session.opening_completed and session.opening_ply_index >= len(opening_moves):
        session.opening_completed = True
        session.opening_completed_fen = board.fen()
        session.opening_completed_at_ply = len(moves_list)
        if not board.is_game_over(claim_draw=False):
            session.status = "free_play"
            session.phase = "engine"
        just_completed = True

    return just_completed


def _finalize_if_terminal(
    db: Session,
    session: PracticeSession,
    board: chess.Board,
    evaluator: Evaluator | None = None,
) -> bool:
    """Finalize session and build post-game report if the board reached a terminal state."""
    outcome = _board_terminal_outcome(board, session.user_side)
    if outcome is None:
        return False
    result_str, termination = outcome
    session.status = "completed"
    session.phase = "ended"
    session.result = result_str
    session.termination = termination
    session.finished_at = utc_now()
    report = build_practice_report(db, session, evaluator=evaluator)
    session.report_json = json.dumps(report)
    return True


def _serialize_session(
    db: Session,
    session: PracticeSession,
    *,
    reveal_expected: bool = False,
) -> dict[str, Any]:
    entry = db.get(OpeningsCatalog, session.family_id)
    opening_moves: list[str] = json.loads(session.opening_moves_json or "[]")
    moves: list[dict[str, Any]] = json.loads(session.moves_json or "[]")
    deviations: list[dict[str, Any]] = json.loads(session.deviations_json or "[]")
    queue: list[str] = json.loads(session.variation_queue_json or "[]") if session.variation_queue_json else []
    board = _board_from_moves(moves, session.current_fen)
    side_to_move = _side_to_move(board)

    next_expected_san: str | None = None
    if not session.opening_completed and session.opening_ply_index < len(opening_moves):
        if session.mode == "guided" or reveal_expected:
            next_expected_san = opening_moves[session.opening_ply_index]

    visible_opening_moves: list[str] = []
    if session.mode == "guided" or session.status == "completed" or session.opening_completed:
        visible_opening_moves = opening_moves

    pending_deviation: dict[str, Any] | None = None
    if session.status == "deviated" and deviations:
        last_dev = deviations[-1]
        pending_deviation = {
            "ply": last_dev["ply"],
            "played_san": last_dev["played_san"],
            "expected_san": (
                last_dev["expected_san"]
                if (session.mode == "guided" or reveal_expected)
                else None
            ),
            "expected_revealed": bool(session.mode == "guided" or reveal_expected),
        }

    # Include matching course move notes for guided mode cleanly
    opening_notes: list[dict[str, Any]] = []
    if session.mode == "guided":
        for course in map_courses_by_family_id(load_all_courses(include_drafts=False)).get(
            session.family_id, []
        ):
            for ln in course.lines:
                if line_id_hash(ln.moves) == session.variation_id:
                    opening_notes = [{"ply": n.ply, "text": n.text} for n in ln.notes]
                    break

    report = json.loads(session.report_json) if session.report_json else None
    diff_profile = resolve_difficulty(session.difficulty)
    strength_label = resolve_strength_label(session.difficulty, session.opponent_elo)

    queue_index = queue.index(session.variation_id) if session.variation_id in queue else 0
    has_next_in_queue = bool(queue and queue_index + 1 < len(queue))

    is_user_turn = (
        session.status in ("in_opening", "free_play")
        and side_to_move == session.user_side
        and not board.is_game_over(claim_draw=False)
    )
    engine_turn_pending = (
        session.status == "free_play"
        and side_to_move != session.user_side
        and not board.is_game_over(claim_draw=False)
    )

    return {
        "id": session.id,
        "family_id": session.family_id,
        "opening_name": entry.name if entry else session.family_id,
        "eco_range": entry.eco_range if entry else "",
        "variation_id": session.variation_id,
        "variation_name": session.variation_name,
        "opening_moves": visible_opening_moves,
        "opening_total_plies": len(opening_moves),
        "opening_ply_index": session.opening_ply_index,
        "opening_completed": session.opening_completed,
        "opening_completed_fen": session.opening_completed_fen,
        "opening_completed_at_ply": session.opening_completed_at_ply,
        "user_side": session.user_side,
        "difficulty": session.difficulty,
        "opponent_elo": session.opponent_elo,
        "difficulty_label": strength_label,
        "mode": session.mode,
        "status": session.status,
        "phase": session.phase,
        "current_fen": session.current_fen,
        "side_to_move": side_to_move,
        "is_user_turn": is_user_turn,
        "engine_turn_pending": engine_turn_pending,
        "can_claim_draw": board.can_claim_draw(),
        "moves": moves,
        "next_expected_san": next_expected_san,
        "pending_deviation": pending_deviation,
        "correct_opening_moves": session.correct_opening_moves,
        "deviation_count": session.deviation_count,
        "deviations": deviations,
        "opening_notes": opening_notes,
        "result": session.result,
        "termination": session.termination,
        "state_version": session.state_version,
        "queue_total": len(queue) if queue else 0,
        "queue_position": (queue_index + 1) if queue else 0,
        "has_next_in_queue": has_next_in_queue,
        "report": report,
        "created_at": session.created_at,
        "updated_at": session.updated_at,
        "finished_at": session.finished_at,
    }


def create_practice_session(
    db: Session,
    *,
    family_id: str,
    variation_mode: str = "specific",
    variation_id: str | None = None,
    user_side: str = "white",
    difficulty: str = "club",
    opponent_elo: int | None = None,
    mode: str = "guided",
) -> dict[str, Any]:
    """Create a new full-game Opening Practice session cleanly from the ECO catalog."""
    entry = db.get(OpeningsCatalog, family_id)
    if entry is None:
        raise LookupError(f"Opening catalog family '{family_id}' not found.")

    v_mode = variation_mode.strip().lower()
    if v_mode not in VALID_VARIATION_MODES:
        raise PracticeValidationError(f"Invalid variation_mode '{variation_mode}'.")

    side_raw = user_side.strip().lower()
    if side_raw not in VALID_USER_SIDES:
        raise PracticeValidationError(f"Invalid user_side '{user_side}'.")
    resolved_side = secrets.choice(["white", "black"]) if side_raw == "random" else side_raw

    resolved_diff = resolve_difficulty(difficulty).id
    resolved_elo = validate_custom_elo(opponent_elo)
    mode_norm = mode.strip().lower()
    if mode_norm not in VALID_MODES:
        raise PracticeValidationError(f"Invalid practice mode '{mode}'.")

    variations = list_family_variations(db, family_id)
    if not variations:
        raise PracticeValidationError(
            f"No legal ECO variations found for '{entry.name}'."
        )

    queue_ids: list[str] | None = None
    if v_mode == "random":
        chosen = secrets.choice(variations)
    elif v_mode == "all":
        queue_ids = [v["id"] for v in variations]
        chosen = variations[0]
    else:
        if variation_id:
            chosen = next((v for v in variations if v["id"] == variation_id), None)
            if chosen is None:
                raise LookupError(
                    f"Variation '{variation_id}' not found inside '{family_id}'."
                )
        else:
            chosen = variations[0]

    opening_moves, _ = _validate_and_replay_san_line(chosen["moves"])
    board = chess.Board()
    moves_list: list[dict[str, Any]] = []

    session = PracticeSession(
        family_id=family_id,
        variation_id=chosen["id"],
        variation_name=chosen["name"],
        opening_moves_json=json.dumps(opening_moves),
        variation_queue_json=json.dumps(queue_ids) if queue_ids else None,
        user_side=resolved_side,
        difficulty=resolved_diff,
        opponent_elo=resolved_elo,
        mode=mode_norm,
        status="in_opening",
        phase="opening",
        moves_json="[]",
        current_fen=board.fen(),
        opening_ply_index=0,
        opening_completed=False,
        correct_opening_moves=0,
        deviation_count=0,
        deviations_json="[]",
        state_version=1,
    )

    _advance_forced_opening_if_computer_turn(session, board, moves_list, opening_moves)
    session.moves_json = json.dumps(moves_list)
    session.current_fen = board.fen()

    db.add(session)
    db.flush()
    _finalize_if_terminal(db, session, board, evaluator=None)
    db.commit()
    db.refresh(session)
    return _serialize_session(db, session)


def get_practice_session(
    db: Session,
    session_id: int,
    *,
    reveal_expected: bool = False,
) -> dict[str, Any]:
    """Fetch a practice session by ID."""
    session = db.get(PracticeSession, session_id)
    if session is None:
        raise LookupError(f"Practice session #{session_id} not found.")
    return _serialize_session(db, session, reveal_expected=reveal_expected)


def _parse_user_move(board: chess.Board, raw_move: str) -> chess.Move:
    cleaned = (raw_move or "").strip()
    if not cleaned:
        raise PracticeValidationError("Move cannot be empty.")
    try:
        mv = chess.Move.from_uci(cleaned.lower())
        if mv in board.legal_moves:
            return mv
    except ValueError:
        pass
    try:
        return board.parse_san(cleaned)
    except ValueError as exc:
        raise PracticeValidationError(f"Illegal move '{raw_move}' in current position.") from exc


def submit_user_move(
    db: Session,
    session_id: int,
    *,
    move_str: str,
    expected_version: int | None = None,
    evaluator: Evaluator | None = None,
) -> dict[str, Any]:
    """Validate and apply a user move, enforcing the forced opening line or detecting deviations."""
    session = db.get(PracticeSession, session_id)
    if session is None:
        raise LookupError(f"Practice session #{session_id} not found.")

    if expected_version is not None and session.state_version != expected_version:
        raise PracticeStateConflictError(
            "Board state has changed since this request started; refresh and try again."
        )
    if session.status == "completed":
        raise PracticeStateConflictError("Game is already over.")
    if session.status == "deviated":
        raise PracticeStateConflictError(
            "Resolve the current deviation (retry, continue free play, or restart) before playing."
        )

    moves_list: list[dict[str, Any]] = json.loads(session.moves_json or "[]")
    board = _board_from_moves(moves_list, session.current_fen)
    expected_turn = chess.WHITE if session.user_side == "white" else chess.BLACK
    if board.turn != expected_turn:
        raise PracticeStateConflictError("It is currently the computer's turn.")

    played_move = _parse_user_move(board, move_str)
    opening_moves: list[str] = json.loads(session.opening_moves_json or "[]")
    deviations: list[dict[str, Any]] = json.loads(session.deviations_json or "[]")

    fen_before = board.fen()
    played_san = board.san(played_move)
    color_str = _side_to_move(board)

    if session.status == "in_opening" and not session.opening_completed:
        expected_san = opening_moves[session.opening_ply_index]
        try:
            expected_move = board.parse_san(expected_san)
        except ValueError as exc:
            raise PracticeValidationError(
                f"Stored opening line move '{expected_san}' is illegal in position."
            ) from exc

        if played_move == expected_move:
            board.push(played_move)
            moves_list.append(
                {
                    "ply": len(moves_list) + 1,
                    "san": played_san,
                    "uci": played_move.uci(),
                    "fen_before": fen_before,
                    "fen_after": board.fen(),
                    "color": color_str,
                    "source": "user_opening",
                    "expected_san": expected_san,
                    "is_opening_move": True,
                }
            )
            session.opening_ply_index += 1
            session.correct_opening_moves += 1

            # Immediately enforce computer's forced reply if inside opening sequence
            _advance_forced_opening_if_computer_turn(session, board, moves_list, opening_moves)
        else:
            # Record deviation cleanly without silently changing selected variation
            board.push(played_move)
            ply_num = len(moves_list) + 1
            moves_list.append(
                {
                    "ply": ply_num,
                    "san": played_san,
                    "uci": played_move.uci(),
                    "fen_before": fen_before,
                    "fen_after": board.fen(),
                    "color": color_str,
                    "source": "user_deviation",
                    "expected_san": expected_san,
                    "is_opening_move": True,
                }
            )
            deviations.append(
                {
                    "ply": ply_num,
                    "fen_before": fen_before,
                    "played_san": played_san,
                    "played_uci": played_move.uci(),
                    "expected_san": expected_san,
                    "action": "pending",
                }
            )
            session.deviations_json = json.dumps(deviations)
            session.deviation_count += 1
            session.status = "deviated"
    else:
        board.push(played_move)
        moves_list.append(
            {
                "ply": len(moves_list) + 1,
                "san": played_san,
                "uci": played_move.uci(),
                "fen_before": fen_before,
                "fen_after": board.fen(),
                "color": color_str,
                "source": "user_free",
                "expected_san": None,
                "is_opening_move": False,
            }
        )

    session.moves_json = json.dumps(moves_list)
    session.current_fen = board.fen()
    session.state_version += 1
    session.updated_at = utc_now()

    _finalize_if_terminal(db, session, board, evaluator=evaluator)
    db.commit()
    db.refresh(session)
    return _serialize_session(db, session)


def resolve_deviation(
    db: Session,
    session_id: int,
    *,
    action: str,
    expected_version: int | None = None,
) -> dict[str, Any]:
    """Retry the position, continue in free-play mode, or restart the variation after a deviation."""
    session = db.get(PracticeSession, session_id)
    if session is None:
        raise LookupError(f"Practice session #{session_id} not found.")
    if expected_version is not None and session.state_version != expected_version:
        raise PracticeStateConflictError("Board state changed; refresh and try again.")

    act = action.strip().lower()
    if act == "restart":
        return restart_practice_session(db, session_id)

    if session.status != "deviated":
        raise PracticeStateConflictError("Session does not have an unresolved deviation.")

    moves_list: list[dict[str, Any]] = json.loads(session.moves_json or "[]")
    deviations: list[dict[str, Any]] = json.loads(session.deviations_json or "[]")

    if act == "retry":
        if moves_list and moves_list[-1].get("source") == "user_deviation":
            removed = moves_list.pop()
            session.current_fen = removed["fen_before"]
        if deviations:
            deviations[-1]["action"] = "retried"
        session.status = "in_opening"
        session.phase = "opening"
        session.moves_json = json.dumps(moves_list)
        session.deviations_json = json.dumps(deviations)
        session.state_version += 1
        session.updated_at = utc_now()
        db.commit()
        db.refresh(session)
        return _serialize_session(db, session)

    if act == "continue_free_play":
        if deviations:
            deviations[-1]["action"] = "free_play"
        session.deviations_json = json.dumps(deviations)
        session.status = "free_play"
        session.phase = "engine"
        session.state_version += 1
        session.updated_at = utc_now()
        board = chess.Board(session.current_fen)
        _finalize_if_terminal(db, session, board, evaluator=None)
        db.commit()
        db.refresh(session)
        return _serialize_session(db, session)

    raise PracticeValidationError(
        f"Invalid deviation action '{action}'. Use 'retry', 'continue_free_play', or 'restart'."
    )


def apply_engine_move_to_session(
    db: Session,
    session_id: int,
    *,
    evaluator: Evaluator | None = None,
    browser_move_uci: str | None = None,
    expected_version: int | None = None,
) -> dict[str, Any]:
    """Generate (or accept from browser WASM) and commit the computer's engine move post-opening."""
    session = db.get(PracticeSession, session_id)
    if session is None:
        raise LookupError(f"Practice session #{session_id} not found.")

    if expected_version is not None and session.state_version != expected_version:
        raise PracticeStateConflictError(
            "Stale engine response ignored because a newer board state exists."
        )
    if session.status == "completed":
        raise PracticeStateConflictError("Game is already completed.")
    if session.status == "in_opening" and not session.opening_completed:
        raise PracticeStateConflictError(
            "Engine cannot override predefined opening moves while in the opening sequence."
        )
    if session.status != "free_play":
        raise PracticeStateConflictError(
            f"Engine move not allowed while status is '{session.status}'."
        )

    moves_list: list[dict[str, Any]] = json.loads(session.moves_json or "[]")
    board = _board_from_moves(moves_list, session.current_fen)
    user_color = chess.WHITE if session.user_side == "white" else chess.BLACK
    if board.turn == user_color:
        raise PracticeStateConflictError("It is currently the user's turn.")
    if board.is_game_over(claim_draw=False):
        _finalize_if_terminal(db, session, board, evaluator=evaluator)
        db.commit()
        db.refresh(session)
        return _serialize_session(db, session)

    version_before_engine = session.state_version

    if browser_move_uci is not None:
        move_uci = browser_move_uci.strip().lower()
    else:
        if evaluator is None:
            raise StockfishError("Engine evaluator is unavailable.")
        play_res = evaluator.play_move(
            session.current_fen,
            difficulty=session.difficulty,
            uci_elo=session.opponent_elo,
        )
        move_uci = play_res.move_uci

    # Reload/re-check version to guarantee engine latency never overwrites newer state
    db.refresh(session)
    if session.state_version != version_before_engine or session.status != "free_play":
        raise PracticeStateConflictError(
            "Engine response discarded because game state changed while engine was thinking."
        )

    try:
        mv = chess.Move.from_uci(move_uci)
    except ValueError as exc:
        raise PracticeValidationError(f"Invalid engine UCI move '{move_uci}'.") from exc
    if mv not in board.legal_moves:
        raise PracticeValidationError(f"Engine returned illegal move '{move_uci}'.")

    fen_before = board.fen()
    san = board.san(mv)
    color_str = _side_to_move(board)
    board.push(mv)

    moves_list: list[dict[str, Any]] = json.loads(session.moves_json or "[]")
    moves_list.append(
        {
            "ply": len(moves_list) + 1,
            "san": san,
            "uci": mv.uci(),
            "fen_before": fen_before,
            "fen_after": board.fen(),
            "color": color_str,
            "source": "engine",
            "expected_san": None,
            "is_opening_move": False,
        }
    )

    session.moves_json = json.dumps(moves_list)
    session.current_fen = board.fen()
    session.state_version += 1
    session.updated_at = utc_now()

    _finalize_if_terminal(db, session, board, evaluator=evaluator)
    db.commit()
    db.refresh(session)
    return _serialize_session(db, session)


def undo_practice_move(db: Session, session_id: int) -> dict[str, Any]:
    """Undo back to the user's previous decision point, restoring opening state cleanly if applicable."""
    session = db.get(PracticeSession, session_id)
    if session is None:
        raise LookupError(f"Practice session #{session_id} not found.")
    if session.status == "completed":
        raise PracticeStateConflictError("Cannot undo moves after game completion; restart instead.")

    moves_list: list[dict[str, Any]] = json.loads(session.moves_json or "[]")
    opening_moves: list[str] = json.loads(session.opening_moves_json or "[]")
    deviations: list[dict[str, Any]] = json.loads(session.deviations_json or "[]")

    if session.status == "deviated" and moves_list and moves_list[-1].get("source") == "user_deviation":
        return resolve_deviation(db, session_id, action="retry")

    min_plies = 1 if (session.user_side == "black" and len(opening_moves) >= 1) else 0
    if len(moves_list) <= min_plies:
        raise PracticeStateConflictError("Already at the initial move of this practice session.")

    # Pop computer reply (if computer moved last), then pop user's last move cleanly
    if moves_list[-1]["color"] != session.user_side and len(moves_list) > min_plies:
        moves_list.pop()
    if moves_list and moves_list[-1]["color"] == session.user_side:
        moves_list.pop()

    # Recompute current FEN, opening_ply_index, and whether free play was entered via prior deviation
    board = chess.Board()
    for m in moves_list:
        board.push_uci(m["uci"])

    continued_free_play = any(
        d.get("action") == "free_play" and d.get("ply", 0) <= len(moves_list)
        for d in deviations
    )
    opening_matched_plies = 0
    if not continued_free_play:
        for idx, m in enumerate(moves_list):
            if idx < len(opening_moves) and m.get("source") in ("opening_forced", "user_opening"):
                opening_matched_plies += 1
            else:
                break

    session.moves_json = json.dumps(moves_list)
    session.current_fen = board.fen()
    session.opening_ply_index = opening_matched_plies
    session.opening_completed = (not continued_free_play) and (
        opening_matched_plies >= len(opening_moves)
    )
    if continued_free_play or session.opening_completed:
        session.status = "free_play"
        session.phase = "engine"
    else:
        session.status = "in_opening"
        session.phase = "opening"
        session.opening_completed_fen = None
        session.opening_completed_at_ply = None

    session.state_version += 1
    session.updated_at = utc_now()
    db.commit()
    db.refresh(session)
    return _serialize_session(db, session)


def restart_practice_session(
    db: Session,
    session_id: int,
    *,
    variation_id: str | None = None,
) -> dict[str, Any]:
    """Restart the current session (or switch cleanly to another variation in the same family)."""
    session = db.get(PracticeSession, session_id)
    if session is None:
        raise LookupError(f"Practice session #{session_id} not found.")

    if variation_id and variation_id != session.variation_id:
        variations = list_family_variations(db, session.family_id)
        chosen = next((v for v in variations if v["id"] == variation_id), None)
        if chosen is None:
            raise LookupError(
                f"Variation '{variation_id}' not found inside '{session.family_id}'."
            )
        opening_moves, _ = _validate_and_replay_san_line(chosen["moves"])
        session.variation_id = chosen["id"]
        session.variation_name = chosen["name"]
        session.opening_moves_json = json.dumps(opening_moves)
    else:
        opening_moves = json.loads(session.opening_moves_json or "[]")

    board = chess.Board()
    moves_list: list[dict[str, Any]] = []
    session.status = "in_opening"
    session.phase = "opening"
    session.opening_ply_index = 0
    session.opening_completed = False
    session.opening_completed_fen = None
    session.opening_completed_at_ply = None
    session.correct_opening_moves = 0
    session.deviation_count = 0
    session.deviations_json = "[]"
    session.result = None
    session.termination = None
    session.report_json = None
    session.finished_at = None

    _advance_forced_opening_if_computer_turn(session, board, moves_list, opening_moves)
    session.moves_json = json.dumps(moves_list)
    session.current_fen = board.fen()
    session.state_version += 1
    session.updated_at = utc_now()

    _finalize_if_terminal(db, session, board, evaluator=None)
    db.commit()
    db.refresh(session)
    return _serialize_session(db, session)


def resign_practice_session(
    db: Session,
    session_id: int,
    *,
    evaluator: Evaluator | None = None,
) -> dict[str, Any]:
    """Resign the current practice game and generate the post-game report."""
    session = db.get(PracticeSession, session_id)
    if session is None:
        raise LookupError(f"Practice session #{session_id} not found.")
    if session.status == "completed":
        return _serialize_session(db, session)

    session.status = "completed"
    session.phase = "ended"
    session.result = "loss"
    session.termination = "resignation"
    session.finished_at = utc_now()
    session.state_version += 1
    session.updated_at = utc_now()
    report = build_practice_report(db, session, evaluator=evaluator)
    session.report_json = json.dumps(report)
    db.commit()
    db.refresh(session)
    return _serialize_session(db, session)


def claim_draw_practice_session(
    db: Session,
    session_id: int,
    *,
    evaluator: Evaluator | None = None,
) -> dict[str, Any]:
    """Claim threefold repetition or 50-move rule draw when legally available."""
    session = db.get(PracticeSession, session_id)
    if session is None:
        raise LookupError(f"Practice session #{session_id} not found.")
    if session.status == "completed":
        return _serialize_session(db, session)

    moves_list: list[dict[str, Any]] = json.loads(session.moves_json or "[]")
    board = _board_from_moves(moves_list, session.current_fen)
    if not board.can_claim_draw():
        raise PracticeStateConflictError("Draw cannot be claimed in the current position.")

    termination = (
        "threefold_repetition"
        if board.can_claim_threefold_repetition()
        else "fifty_move_rule"
    )
    session.status = "completed"
    session.phase = "ended"
    session.result = "draw"
    session.termination = termination
    session.finished_at = utc_now()
    session.state_version += 1
    session.updated_at = utc_now()
    report = build_practice_report(db, session, evaluator=evaluator)
    session.report_json = json.dumps(report)
    db.commit()
    db.refresh(session)
    return _serialize_session(db, session)


def next_queue_session(db: Session, session_id: int) -> dict[str, Any]:
    """Start the next variation session when practicing all variations in sequence."""
    prev = db.get(PracticeSession, session_id)
    if prev is None:
        raise LookupError(f"Practice session #{session_id} not found.")
    queue: list[str] = json.loads(prev.variation_queue_json or "[]") if prev.variation_queue_json else []
    if not queue or prev.variation_id not in queue:
        raise PracticeStateConflictError("No active multi-variation queue on this session.")
    idx = queue.index(prev.variation_id)
    if idx + 1 >= len(queue):
        raise PracticeStateConflictError("All variations in this queue have been practiced.")

    next_vid = queue[idx + 1]
    variations = list_family_variations(db, prev.family_id)
    chosen = next((v for v in variations if v["id"] == next_vid), None)
    if chosen is None:
        raise LookupError(f"Next variation '{next_vid}' not found.")

    opening_moves, _ = _validate_and_replay_san_line(chosen["moves"])
    board = chess.Board()
    moves_list: list[dict[str, Any]] = []

    new_sess = PracticeSession(
        family_id=prev.family_id,
        variation_id=chosen["id"],
        variation_name=chosen["name"],
        opening_moves_json=json.dumps(opening_moves),
        variation_queue_json=json.dumps(queue),
        user_side=prev.user_side,
        difficulty=prev.difficulty,
        opponent_elo=prev.opponent_elo,
        mode=prev.mode,
        status="in_opening",
        phase="opening",
        moves_json="[]",
        current_fen=board.fen(),
        opening_ply_index=0,
        opening_completed=False,
        correct_opening_moves=0,
        deviation_count=0,
        deviations_json="[]",
        state_version=1,
    )
    _advance_forced_opening_if_computer_turn(new_sess, board, moves_list, opening_moves)
    new_sess.moves_json = json.dumps(moves_list)
    new_sess.current_fen = board.fen()

    db.add(new_sess)
    db.flush()
    _finalize_if_terminal(db, new_sess, board, evaluator=None)
    db.commit()
    db.refresh(new_sess)
    return _serialize_session(db, new_sess)


def build_practice_report(
    db: Session,
    session: PracticeSession,
    *,
    evaluator: Evaluator | None = None,
) -> dict[str, Any]:
    """Build an honest post-game practice report from recorded session moves and optional engine analysis."""
    entry = db.get(OpeningsCatalog, session.family_id)
    moves: list[dict[str, Any]] = json.loads(session.moves_json or "[]")
    opening_moves: list[str] = json.loads(session.opening_moves_json or "[]")
    deviations: list[dict[str, Any]] = json.loads(session.deviations_json or "[]")

    inaccurate_opening_moves: list[dict[str, Any]] = []
    key_positions: list[dict[str, Any]] = []
    analysis_available = False

    if session.opening_completed and session.opening_completed_fen:
        key_positions.append(
            {
                "ply": session.opening_completed_at_ply or len(opening_moves),
                "label": "Opening transition",
                "fen": session.opening_completed_fen,
                "note": f"Completed {len(opening_moves)} plies; Stockfish took over cleanly.",
            }
        )

    for dev in deviations[:4]:
        key_positions.append(
            {
                "ply": dev["ply"],
                "label": "Variation deviation",
                "fen": dev["fen_before"],
                "note": f"Played {dev['played_san']} instead of expected {dev['expected_san']}.",
            }
        )

    # Evaluate only real user opening/early-transition moves if a working engine is available.
    user_opening_candidates = [
        m for m in moves if m.get("color") == session.user_side and m.get("is_opening_move")
    ]
    if evaluator is not None and user_opening_candidates:
        try:
            for mv in user_opening_candidates[:16]:
                before_lines = evaluate_with_cache(db, evaluator, mv["fen_before"], depth=10, multipv=1)
                after_lines = evaluate_with_cache(db, evaluator, mv["fen_after"], depth=10, multipv=1)
                analysis_available = True
                if not before_lines or not after_lines:
                    continue
                b_turn_white = mv["color"] == "white"
                win_before = eval_to_mover_win_pct(
                    before_lines[0].cp,
                    before_lines[0].mate,
                    mover_color=mv["color"],
                    turn_after_is_white=b_turn_white,
                )
                win_after = eval_to_mover_win_pct(
                    after_lines[0].cp,
                    after_lines[0].mate,
                    mover_color=mv["color"],
                    turn_after_is_white=not b_turn_white,
                )
                cls = classify_move(
                    win_before,
                    win_after,
                    is_best_move=(before_lines[0].move_uci == mv["uci"]),
                    is_book=False,
                )
                loss = round(max(0.0, win_before - win_after), 1)
                if cls in ("inaccuracy", "mistake", "blunder"):
                    best_san = None
                    if before_lines[0].move_uci:
                        try:
                            b_pos = chess.Board(mv["fen_before"])
                            best_san = b_pos.san(chess.Move.from_uci(before_lines[0].move_uci))
                        except ValueError:
                            best_san = None
                    inaccurate_opening_moves.append(
                        {
                            "ply": mv["ply"],
                            "san": mv["san"],
                            "classification": cls,
                            "win_pct_loss": loss,
                            "best_san": best_san,
                        }
                    )
                    key_positions.append(
                        {
                            "ply": mv["ply"],
                            "label": f"Opening {cls}",
                            "fen": mv["fen_before"],
                            "note": (
                                f"{mv['san']} lost {loss:.1f} win%"
                                + (f" (best: {best_san})." if best_san else ".")
                            ),
                        }
                    )
        except StockfishError:
            analysis_available = False
            inaccurate_opening_moves = []

    if moves:
        last_mv = moves[-1]
        key_positions.append(
            {
                "ply": last_mv["ply"],
                "label": "Final position",
                "fen": last_mv["fen_after"],
                "note": f"Ended with {last_mv['san']} ({session.termination or 'completed'}).",
            }
        )

    improvements: list[str] = []
    if session.deviation_count > 0:
        first_dev = deviations[0]
        improvements.append(
            f"Review ply {first_dev['ply']}: remember {first_dev['expected_san']} instead of {first_dev['played_san']}."
        )
    if not session.opening_completed:
        improvements.append(
            f"Finish all {len(opening_moves)} plies of {session.variation_name} cleanly before branching into free play."
        )
    if inaccurate_opening_moves:
        worst = max(inaccurate_opening_moves, key=lambda x: x["win_pct_loss"])
        improvements.append(
            f"Tighten play around ply {worst['ply']} ({worst['san']} lost {worst['win_pct_loss']:.1f} win%)"
            + (f"; check {worst['best_san']}." if worst.get("best_san") else ".")
        )
    if session.opening_completed and session.result == "loss":
        improvements.append(
            "Opening recall held cleanly; review the transition from the final opening position into the early middlegame."
        )
    if not improvements:
        improvements.append(
            "Opening theory completed without deviations; step up difficulty or practice another branch next."
        )

    return {
        "session_id": session.id,
        "opening_name": entry.name if entry else session.family_id,
        "family_id": session.family_id,
        "eco_range": entry.eco_range if entry else "",
        "variation_id": session.variation_id,
        "variation_name": session.variation_name,
        "user_side": session.user_side,
        "difficulty": session.difficulty,
        "opponent_elo": session.opponent_elo,
        "mode": session.mode,
        "opening_completed": session.opening_completed,
        "opening_total_plies": len(opening_moves),
        "correct_opening_moves": session.correct_opening_moves,
        "deviation_count": session.deviation_count,
        "deviations": deviations,
        "inaccurate_opening_moves": inaccurate_opening_moves,
        "analysis_available": analysis_available,
        "result": session.result,
        "termination": session.termination,
        "total_plies": len(moves),
        "key_positions": key_positions[:6],
        "areas_for_improvement": improvements,
    }


def list_practice_history(
    db: Session,
    *,
    family_id: str | None = None,
    limit: int = 30,
) -> dict[str, Any]:
    """Return past & active practice sessions plus recently practiced openings."""
    stmt = select(PracticeSession).order_by(PracticeSession.updated_at.desc(), PracticeSession.id.desc())
    if family_id:
        stmt = stmt.where(PracticeSession.family_id == family_id)
    sessions = list(db.scalars(stmt.limit(limit)).all())

    catalog_map = {
        row.family_id: row
        for row in db.scalars(select(OpeningsCatalog)).all()
    }

    items: list[dict[str, Any]] = []
    recent_families_seen: set[str] = set()
    recently_practiced: list[dict[str, Any]] = []

    for sess in sessions:
        entry = catalog_map.get(sess.family_id)
        moves = json.loads(sess.moves_json or "[]")
        items.append(
            {
                "id": sess.id,
                "family_id": sess.family_id,
                "opening_name": entry.name if entry else sess.family_id,
                "eco_range": entry.eco_range if entry else "",
                "variation_id": sess.variation_id,
                "variation_name": sess.variation_name,
                "user_side": sess.user_side,
                "difficulty": sess.difficulty,
                "opponent_elo": sess.opponent_elo,
                "mode": sess.mode,
                "status": sess.status,
                "opening_completed": sess.opening_completed,
                "correct_opening_moves": sess.correct_opening_moves,
                "deviation_count": sess.deviation_count,
                "result": sess.result,
                "termination": sess.termination,
                "total_plies": len(moves),
                "created_at": sess.created_at,
                "finished_at": sess.finished_at,
            }
        )
        if sess.family_id not in recent_families_seen and entry is not None:
            recent_families_seen.add(sess.family_id)
            recently_practiced.append(
                {
                    "family_id": entry.family_id,
                    "name": entry.name,
                    "eco_range": entry.eco_range,
                    "last_practiced_at": sess.updated_at,
                    "last_variation_name": sess.variation_name,
                    "last_result": sess.result,
                }
            )

    return {
        "sessions": items,
        "recently_practiced": recently_practiced[:8],
    }


def get_practice_recommendations(
    db: Session,
    env_settings: Settings,
    *,
    limit: int = 6,
) -> dict[str, Any]:
    """Recommend practice openings grounded strictly in stored user game history."""
    scored, _, _ = score_all_catalog_entries(db, env_settings)
    practice_counts = dict(
        db.execute(
            select(PracticeSession.family_id, func.count(PracticeSession.id)).group_by(
                PracticeSession.family_id
            )
        ).all()
    )

    with_history = [item for item in scored if item[1].stats.total_games > 0]
    if not with_history:
        return {
            "has_game_history": False,
            "recommendations": [],
        }

    ranked: list[tuple[float, dict[str, Any]]] = []
    for entry, fit, _, _ in with_history:
        st = fit.stats
        p_count = int(practice_counts.get(entry.family_id, 0))
        reasons: list[str] = []
        priority = fit.relevance + fit.struggle

        if st.score_fraction < 0.5 and st.total_games >= 2:
            reasons.append(
                f"Low score ({st.score_pct:.0f}% across {st.total_games} games, {st.played_games} played / {st.faced_games} faced)"
            )
            priority += 20.0 * (0.5 - st.score_fraction)
        if st.error_rate_pct is not None and st.error_rate_pct >= 10.0 and st.analyzed_games >= 1:
            reasons.append(
                f"{st.error_rate_pct:.1f}% non-book error rate in {st.analyzed_games} analyzed games"
            )
            priority += st.error_rate_pct * 0.5
        if st.total_games >= 3 and p_count == 0:
            reasons.append(
                f"Encountered {st.total_games} times in your games with no practice sessions yet"
            )
            priority += 8.0

        if not reasons:
            reasons.append(
                f"Appears in {st.total_games} stored games ({st.score_pct:.0f}% score); sharpen key lines"
            )

        ranked.append(
            (
                priority,
                {
                    "family_id": entry.family_id,
                    "name": entry.name,
                    "eco_range": entry.eco_range,
                    "chooser": entry.chooser,
                    "level": entry.level,
                    "style": entry.style,
                    "theory": entry.theory,
                    "line_count": entry.line_count,
                    "games_in_family": st.total_games,
                    "played_games": st.played_games,
                    "faced_games": st.faced_games,
                    "score_pct": st.score_pct,
                    "error_rate_pct": st.error_rate_pct,
                    "practice_sessions_count": p_count,
                    "reason": "; ".join(reasons) + ".",
                },
            )
        )

    ranked.sort(key=lambda pair: (-pair[0], -pair[1]["games_in_family"], pair[1]["name"]))
    return {
        "has_game_history": True,
        "recommendations": [item for _, item in ranked[:limit]],
    }
