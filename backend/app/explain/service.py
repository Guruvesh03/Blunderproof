"""LLM explanation generation, caching, move validation, and Ask Coach service."""

import hashlib
import json
import logging
from typing import Any

import chess
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.analysis.facts import _material_balance, find_hanging_pieces
from app.core.config import Settings, get_settings
from app.core.settings_store import read_runtime_settings
from app.db.models import Explanation, Game, LlmUsage, Move
from app.engine.base import EvalLine, Evaluator
from app.engine.cache import evaluate_with_cache
from app.engine.stockfish import StockfishError, StockfishNotConfiguredError
from app.explain.prompts import (
    PROMPT_VERSION,
    build_ask_prompt,
    build_batch_moves_prompt,
    build_coach_system_prompt,
    build_game_summary_prompt,
    build_single_move_prompt,
)
from app.explain.validator import build_allowed_moves_for_position, validate_text_moves
from app.llm.client import LlmGateway, utc_day_str
from app.llm.config import resolve_provider_api_key

logger = logging.getLogger(__name__)

BATCH_SIZE = 6


class AskDailyLimitError(Exception):
    """Raised when the configured daily /api/ask cap is reached."""


def compute_input_hash(kind: str, payload: Any) -> str:
    """Compute a provider-independent SHA-256 hash over kind, prompt_version, and payload."""
    canonical = json.dumps(
        {
            "kind": kind,
            "prompt_version": PROMPT_VERSION,
            "payload": payload,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _parse_best_lines(move: Move) -> list[dict[str, Any]]:
    if not move.best_line_json:
        return []
    try:
        parsed = json.loads(move.best_line_json)
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def _uci_pv_to_san(fen_before: str, pv: list[str], limit: int = 6) -> list[str]:
    try:
        board = chess.Board(fen_before)
    except ValueError:
        return pv[:limit]
    sans: list[str] = []
    for uci in pv[:limit]:
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            break
        if mv not in board.legal_moves:
            break
        sans.append(board.san(mv))
        board.push(mv)
    return sans


def _format_eval_str(cp: int | None, mate: int | None) -> str:
    if mate is not None:
        if mate == 0:
            return "#"
        return f"#{mate}" if mate > 0 else f"-#{abs(mate)}"
    if cp is not None:
        return f"{cp / 100:+.2f}"
    return "0.00"


def build_move_facts_payload(
    game: Game,
    move: Move,
    *,
    rating_label: str,
    deep: bool = False,
) -> dict[str, Any]:
    """Assemble structured engine and python-chess facts for a move."""
    raw_facts: dict[str, Any] = {}
    if move.facts_json:
        try:
            raw_facts = json.loads(move.facts_json)
        except json.JSONDecodeError:
            raw_facts = {}

    best_lines = _parse_best_lines(move)
    top_pv = [str(u) for u in (best_lines[0].get("pv") or [])] if best_lines else []
    best_line_san = _uci_pv_to_san(move.fen_before, top_pv)

    themes: list[str] = []
    tactics = raw_facts.get("tactics_after_reply") or {}
    for key in ("forks", "pins", "skewers", "discovered_attacks"):
        if tactics.get(key):
            themes.append(key.rstrip("s"))
    if tactics.get("back_rank_weakness"):
        themes.append("back_rank")
    if tactics.get("king_safety_issue"):
        themes.append("king_safety")
    if raw_facts.get("hanging_mine_after"):
        themes.append("hanging_piece")
    if raw_facts.get("time_pressure"):
        themes.append("time_pressure")

    eval_swing_win = None
    if move.win_pct_before is not None and move.win_pct_after is not None:
        eval_swing_win = round(move.win_pct_before - move.win_pct_after, 1)

    return {
        "ply": move.ply,
        "move_number": (move.ply + 1) // 2,
        "color": move.color,
        "played": move.san,
        "best": move.best_san or move.san,
        "classification": move.classification,
        "eval_before": _format_eval_str(move.eval_before_cp, move.mate_before),
        "eval_after": _format_eval_str(move.eval_after_cp, move.mate_after),
        "eval_swing_win_pct": eval_swing_win,
        "best_line": best_line_san,
        "detected_themes": themes,
        "blunder_category": move.blunder_category,
        "phase": move.phase,
        "clock_bucket": raw_facts.get("clock_bucket"),
        "time_pressure": bool(raw_facts.get("time_pressure", False)),
        "missed_win": bool(move.missed_win),
        "rating_label": rating_label,
        "deep": deep,
    }


def _store_explanation(
    db: Session,
    *,
    game_id: int | None,
    ply: int | None,
    kind: str,
    provider: str,
    model: str,
    input_hash: str,
    text: str,
) -> Explanation:
    row = Explanation(
        game_id=game_id,
        ply=ply,
        kind=kind,
        provider=provider,
        model=model,
        prompt_version=PROMPT_VERSION,
        input_hash=input_hash,
        text=text,
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
        db.commit()
        return row
    except IntegrityError:
        existing = db.scalar(select(Explanation).where(Explanation.input_hash == input_hash))
        if existing is not None:
            return existing
        raise


def _allowed_moves_for_move(move: Move) -> set[str]:
    best_lines = _parse_best_lines(move)
    extra_lines = [[str(u) for u in (ln.get("pv") or [])] for ln in best_lines]
    return build_allowed_moves_for_position(
        move.fen_before,
        played_uci=move.uci,
        extra_lines_ucis=extra_lines,
    )


def _validate_single_move_json(data: dict[str, Any], allowed_moves: set[str]) -> bool:
    exp = data.get("explanation")
    lesson = data.get("lesson")
    pattern = data.get("pattern")
    if not isinstance(exp, str) or not exp.strip():
        return False
    if lesson is not None and not isinstance(lesson, str):
        return False
    if pattern is not None and not isinstance(pattern, str):
        return False
    combined = f"{exp} {lesson or ''}"
    return validate_text_moves(combined, allowed_moves)


def explain_single_move(
    db: Session,
    game_id: int,
    ply: int,
    *,
    deep: bool = False,
    gateway: LlmGateway | None = None,
    env_settings: Settings | None = None,
) -> dict[str, Any]:
    """Explain one move on demand, using cache first and falling back to template."""
    game = db.scalar(
        select(Game).options(selectinload(Game.moves)).where(Game.id == game_id)
    )
    if game is None:
        raise ValueError(f"Game {game_id} not found.")

    move = next((m for m in game.moves if m.ply == ply), None)
    if move is None:
        raise ValueError(f"Move ply {ply} not found in game {game_id}.")

    cfg = env_settings or get_settings()
    runtime = read_runtime_settings(db, cfg)
    payload = build_move_facts_payload(
        game,
        move,
        rating_label=runtime.my_rating_label,
        deep=deep,
    )
    input_hash = compute_input_hash("move", payload)

    cached = db.scalar(select(Explanation).where(Explanation.input_hash == input_hash))
    if cached is not None:
        stored = json.loads(cached.text)
        return {
            "source": "coach",
            "explanation": stored.get("explanation", ""),
            "lesson": stored.get("lesson", ""),
            "pattern": stored.get("pattern", move.blunder_category or ""),
            "provider": cached.provider,
            "model": cached.model,
            "cached": True,
        }

    gw = gateway or LlmGateway(settings=cfg)
    if gw.has_configured_provider():
        allowed = _allowed_moves_for_move(move)
        messages = [
            {"role": "system", "content": build_coach_system_prompt(runtime.my_rating_label)},
            {"role": "user", "content": build_single_move_prompt(payload, deep=deep)},
        ]
        completion = gw.complete_json(
            db,
            messages,
            validate_fn=lambda d: _validate_single_move_json(d, allowed),
        )
        if completion is not None:
            record = {
                "explanation": str(completion.data["explanation"]).strip(),
                "lesson": str(completion.data.get("lesson") or "").strip(),
                "pattern": str(
                    completion.data.get("pattern") or move.blunder_category or ""
                ).strip(),
            }
            _store_explanation(
                db,
                game_id=game.id,
                ply=move.ply,
                kind="move",
                provider=completion.provider,
                model=completion.model,
                input_hash=input_hash,
                text=json.dumps(record),
            )
            return {
                "source": "coach",
                **record,
                "provider": completion.provider,
                "model": completion.model,
                "cached": False,
            }

    return {
        "source": "template",
        "explanation": move.template_text or f"You played {move.san}.",
        "lesson": "",
        "pattern": move.blunder_category or "",
        "provider": None,
        "model": None,
        "cached": False,
    }


def _explain_move_batch(
    db: Session,
    game: Game,
    batch_moves: list[Move],
    *,
    gateway: LlmGateway,
    rating_label: str,
    env_settings: Settings,
) -> None:
    """Request up to 6 move explanations in one batch, validating each move individually."""
    uncached: list[tuple[Move, dict[str, Any], str]] = []
    for mv in batch_moves:
        payload = build_move_facts_payload(game, mv, rating_label=rating_label, deep=False)
        ihash = compute_input_hash("move", payload)
        if db.scalar(select(Explanation.id).where(Explanation.input_hash == ihash)) is None:
            uncached.append((mv, payload, ihash))

    if not uncached:
        return

    if len(uncached) == 1:
        mv, _, _ = uncached[0]
        explain_single_move(
            db,
            game.id,
            mv.ply,
            deep=False,
            gateway=gateway,
            env_settings=env_settings,
        )
        return

    allowed_by_ply = {mv.ply: _allowed_moves_for_move(mv) for mv, _, _ in uncached}
    hash_by_ply = {mv.ply: ihash for mv, _, ihash in uncached}
    move_by_ply = {mv.ply: mv for mv, _, _ in uncached}

    def _validate_batch(data: dict[str, Any]) -> bool:
        items = data.get("moves")
        if not isinstance(items, list) or not items:
            return False
        matched = 0
        for item in items:
            if not isinstance(item, dict):
                return False
            ply_val = item.get("ply")
            if not isinstance(ply_val, int) or ply_val not in allowed_by_ply:
                return False
            if not _validate_single_move_json(item, allowed_by_ply[ply_val]):
                return False
            matched += 1
        return matched > 0

    messages = [
        {"role": "system", "content": build_coach_system_prompt(rating_label)},
        {
            "role": "user",
            "content": build_batch_moves_prompt([payload for _, payload, _ in uncached]),
        },
    ]
    completion = gateway.complete_json(db, messages, validate_fn=_validate_batch)
    if completion is None:
        return

    for item in completion.data.get("moves", []):
        ply_val = int(item["ply"])
        mv = move_by_ply[ply_val]
        record = {
            "explanation": str(item["explanation"]).strip(),
            "lesson": str(item.get("lesson") or "").strip(),
            "pattern": str(item.get("pattern") or mv.blunder_category or "").strip(),
        }
        _store_explanation(
            db,
            game_id=game.id,
            ply=ply_val,
            kind="move",
            provider=completion.provider,
            model=completion.model,
            input_hash=hash_by_ply[ply_val],
            text=json.dumps(record),
        )


def _generate_game_summary(
    db: Session,
    game: Game,
    *,
    gateway: LlmGateway,
    rating_label: str,
) -> None:
    """Generate and cache one game-summary coach note for an analyzed game."""
    moves = sorted(game.moves, key=lambda m: m.ply)
    my_moves = [m for m in moves if game.my_color is None or m.color == game.my_color]
    my_errors = [
        m for m in my_moves if m.classification in ("inaccuracy", "mistake", "blunder")
    ]

    category_counts: dict[str, int] = {}
    for m in my_errors:
        cat = m.blunder_category or "other"
        category_counts[cat] = category_counts.get(cat, 0) + 1

    summary_payload = {
        "game_id": game.id,
        "result": game.result,
        "opening": game.opening_name,
        "eco": game.eco,
        "my_color": game.my_color,
        "accuracy_me": game.accuracy_me,
        "accuracy_opp": game.accuracy_opp,
        "num_plies": game.num_plies,
        "error_category_counts": category_counts,
        "key_errors": [
            build_move_facts_payload(game, m, rating_label=rating_label, deep=False)
            for m in my_errors[:6]
        ],
        "rating_label": rating_label,
    }
    input_hash = compute_input_hash("game", summary_payload)
    if db.scalar(select(Explanation.id).where(Explanation.input_hash == input_hash)) is not None:
        return

    allowed_all: set[str] = set()
    for m in moves:
        allowed_all.update(_allowed_moves_for_move(m))

    def _validate_summary(data: dict[str, Any]) -> bool:
        strengths = data.get("strengths")
        problems = data.get("recurring_problems")
        focus = data.get("practice_focus")
        if not isinstance(strengths, list) or not isinstance(problems, list) or not isinstance(focus, str):
            return False
        if not focus.strip():
            return False
        combined = " ".join([str(x) for x in strengths + problems] + [focus])
        return validate_text_moves(combined, allowed_all)

    messages = [
        {"role": "system", "content": build_coach_system_prompt(rating_label)},
        {"role": "user", "content": build_game_summary_prompt(summary_payload)},
    ]
    completion = gateway.complete_json(db, messages, validate_fn=_validate_summary)
    if completion is None:
        return

    record = {
        "strengths": [str(s).strip() for s in completion.data.get("strengths", []) if str(s).strip()],
        "recurring_problems": [
            str(p).strip() for p in completion.data.get("recurring_problems", []) if str(p).strip()
        ][:3],
        "practice_focus": str(completion.data["practice_focus"]).strip(),
    }
    _store_explanation(
        db,
        game_id=game.id,
        ply=None,
        kind="game",
        provider=completion.provider,
        model=completion.model,
        input_hash=input_hash,
        text=json.dumps(record),
    )


def generate_game_explanations(
    db: Session,
    game_id: int,
    *,
    gateway: LlmGateway | None = None,
    env_settings: Settings | None = None,
) -> None:
    """Generate batched move coach notes (up to 6/request) and one game summary."""
    cfg = env_settings or get_settings()
    gw = gateway or LlmGateway(settings=cfg)
    if not gw.has_configured_provider():
        return

    game = db.scalar(
        select(Game).options(selectinload(Game.moves)).where(Game.id == game_id)
    )
    if game is None or game.analysis_status != "done":
        return

    runtime = read_runtime_settings(db, cfg)
    moves = sorted(game.moves, key=lambda m: m.ply)
    target_moves = [
        m
        for m in moves
        if (game.my_color is None or m.color == game.my_color)
        and m.classification in ("inaccuracy", "mistake", "blunder")
    ]

    for idx in range(0, len(target_moves), BATCH_SIZE):
        batch = target_moves[idx : idx + BATCH_SIZE]
        _explain_move_batch(
            db,
            game,
            batch,
            gateway=gw,
            rating_label=runtime.my_rating_label,
            env_settings=cfg,
        )

    _generate_game_summary(db, game, gateway=gw, rating_label=runtime.my_rating_label)


def count_ask_requests_today(db: Session) -> int:
    """Count ask-coach explanations generated today (UTC)."""
    today = utc_day_str()
    rows = db.scalars(
        select(Explanation).where(Explanation.kind == "ask")
    ).all()
    return sum(
        1
        for r in rows
        if r.created_at.strftime("%Y-%m-%d") == today
    )


def ask_position_question(
    db: Session,
    *,
    fen: str,
    question: str,
    evaluator: Evaluator | None = None,
    gateway: LlmGateway | None = None,
    env_settings: Settings | None = None,
) -> dict[str, Any]:
    """Answer a question about a FEN using structured engine/board facts and move validation."""
    board = chess.Board(fen)
    cfg = env_settings or get_settings()
    runtime = read_runtime_settings(db, cfg)

    eval_lines: list[EvalLine] = []
    if evaluator is not None:
        try:
            eval_lines = evaluate_with_cache(
                db,
                evaluator,
                fen,
                depth=min(12, cfg.engine_depth),
                multipv=3,
            )
        except (StockfishNotConfiguredError, StockfishError):
            eval_lines = []

    engine_facts = [
        {
            "move_san": _uci_pv_to_san(fen, [ln.move_uci], 1)[0] if ln.move_uci else "",
            "eval": _format_eval_str(ln.cp, ln.mate),
            "pv_san": _uci_pv_to_san(fen, ln.pv, 5),
        }
        for ln in eval_lines
    ]

    facts_payload = {
        "fen": fen,
        "turn": "white" if board.turn == chess.WHITE else "black",
        "in_check": board.is_check(),
        "material_balance_white": _material_balance(board, chess.WHITE),
        "hanging_white": find_hanging_pieces(board, chess.WHITE),
        "hanging_black": find_hanging_pieces(board, chess.BLACK),
        "engine_lines": engine_facts,
        "question": question.strip(),
        "rating_label": runtime.my_rating_label,
    }
    input_hash = compute_input_hash("ask", facts_payload)

    cached = db.scalar(select(Explanation).where(Explanation.input_hash == input_hash))
    if cached is not None:
        return {
            "source": "coach",
            "answer": cached.text,
            "provider": cached.provider,
            "model": cached.model,
            "cached": True,
        }

    used_today = count_ask_requests_today(db)
    if used_today >= cfg.ask_daily_limit:
        raise AskDailyLimitError(
            f"Daily Ask limit reached ({cfg.ask_daily_limit} questions today)."
        )

    gw = gateway or LlmGateway(settings=cfg)
    if gw.has_configured_provider():
        extra_pvs = [ln.pv for ln in eval_lines if ln.pv]
        allowed = build_allowed_moves_for_position(fen, extra_lines_ucis=extra_pvs)
        messages = [
            {"role": "system", "content": build_coach_system_prompt(runtime.my_rating_label)},
            {"role": "user", "content": build_ask_prompt(facts_payload, question)},
        ]
        completion = gw.complete_json(
            db,
            messages,
            validate_fn=lambda d: (
                isinstance(d.get("answer"), str)
                and bool(d["answer"].strip())
                and validate_text_moves(d["answer"], allowed)
            ),
        )
        if completion is not None:
            answer_text = str(completion.data["answer"]).strip()
            _store_explanation(
                db,
                game_id=None,
                ply=None,
                kind="ask",
                provider=completion.provider,
                model=completion.model,
                input_hash=input_hash,
                text=answer_text,
            )
            return {
                "source": "coach",
                "answer": answer_text,
                "provider": completion.provider,
                "model": completion.model,
                "cached": False,
            }

    if engine_facts and engine_facts[0]["move_san"]:
        top = engine_facts[0]
        pv_str = " ".join(top["pv_san"])
        fallback = (
            f"Stockfish prefers {top['move_san']} ({top['eval']})"
            + (f" with line {pv_str}." if pv_str else ".")
        )
    else:
        fallback = "No LLM provider or Stockfish evaluation is available for this position."

    return {
        "source": "template",
        "answer": fallback,
        "provider": None,
        "model": None,
        "cached": False,
    }


def get_llm_usage_summary(
    db: Session,
    *,
    gateway: LlmGateway | None = None,
    env_settings: Settings | None = None,
) -> dict[str, Any]:
    """Return today's LLM usage counts and provider readiness (never exposing API keys)."""
    cfg = env_settings or get_settings()
    gw = gateway or LlmGateway(settings=cfg)
    today = utc_day_str()

    usage_rows = {
        row.provider: row
        for row in db.scalars(select(LlmUsage).where(LlmUsage.date == today)).all()
    }

    providers_out: list[dict[str, Any]] = []
    for p in gw.providers:
        u = usage_rows.get(p.name)
        has_key = bool(resolve_provider_api_key(p, cfg))
        providers_out.append(
            {
                "name": p.name,
                "enabled": p.enabled,
                "has_key": has_key,
                "model": p.model,
                "ready": p.enabled and bool(p.model.strip()) and has_key,
                "daily_request_limit": p.daily_request_limit,
                "requests_today": u.requests if u else 0,
                "tokens_in_today": u.tokens_in if u else 0,
                "tokens_out_today": u.tokens_out if u else 0,
            }
        )

    return {
        "date": today,
        "configured": gw.has_configured_provider(),
        "ask_requests_today": count_ask_requests_today(db),
        "ask_daily_limit": cfg.ask_daily_limit,
        "providers": providers_out,
    }
