"""Lazy, cached LLM primer generator with move-legality and Stockfish trap checks."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from typing import Any

import chess
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import Eco, LlmUsage, OpeningsCatalog, OpeningsCatalogEco
from app.engine.base import Evaluator
from app.engine.stockfish import StockfishError, StockfishEvaluator
from app.llm.client import LlmGateway, utc_day_str
from app.openings.catalog import parse_pgn_sans
from app.openings.pipeline import (
    TRAP_MIN_REFUTATION_WIN_PCT,
    TRAP_PRACTICAL_MIN_LOSS_WIN_PCT,
    _eval_fen_for_side,
)

logger = logging.getLogger(__name__)

MAX_PRIMER_TRAPS = 3
DEFAULT_PRIMER_DAILY_LIMIT = 40


@dataclass(slots=True)
class PrimerGenerationResult:
    """Outcome of retrieving or generating a catalog family primer."""

    family_id: str
    primer_status: str
    reviewed: bool
    cached: bool
    status: str
    message: str | None
    provider: str | None
    model: str | None
    primer: dict[str, Any] | None


def validate_primer_payload(payload: Any) -> bool:
    """Validate primer JSON structure and reject any trap containing an illegal SAN move."""
    if not isinstance(payload, dict):
        return False

    for list_key in ("ideas", "plans", "structures", "mistakes", "traps"):
        if list_key not in payload or not isinstance(payload[list_key], list):
            return False

    if not payload["ideas"] or not payload["plans"]:
        return False

    for trap in payload["traps"][:MAX_PRIMER_TRAPS]:
        if not isinstance(trap, dict):
            return False
        moves = trap.get("moves")
        explanation = str(trap.get("explanation") or "").strip()
        if not isinstance(moves, list) or not moves or not explanation:
            return False
        board = chess.Board()
        for raw_san in moves:
            try:
                board.push_san(str(raw_san))
            except ValueError:
                return False

    return True


def _verify_trap_with_stockfish(
    db: Session,
    trap: dict[str, Any],
    *,
    evaluator: Evaluator,
    default_chooser: str,
    depth: int = 12,
) -> bool:
    """Replay trap moves and run the existing Stockfish bait/refutation win% check."""
    moves = [str(m) for m in (trap.get("moves") or [])]
    if len(moves) < 4:
        return False

    board = chess.Board()
    boards_after: list[chess.Board] = [board.copy()]
    for san in moves:
        try:
            board.push_san(san)
        except ValueError:
            return False
        boards_after.append(board.copy())

    raw_sucker = trap.get("sucker_ply")
    if isinstance(raw_sucker, int) and 2 <= raw_sucker <= len(moves):
        sucker_ply = raw_sucker
    else:
        # Default assumption: second-to-last move is refutation, or look for explicit bait_ply
        bait_ply = trap.get("bait_ply")
        if isinstance(bait_ply, int) and 1 <= bait_ply < len(moves):
            sucker_ply = bait_ply + 1
        else:
            sucker_ply = max(2, len(moves) - 1)

    benefit = str(trap.get("side_to_benefit") or default_chooser).strip().lower()
    if benefit not in ("white", "black"):
        benefit = "white" if sucker_ply % 2 == 0 else "black"
    victim = "black" if benefit == "white" else "white"

    before_sucker = boards_after[sucker_ply - 1]
    after_sucker = boards_after[sucker_ply]

    victim_best_win = _eval_fen_for_side(
        db, evaluator, before_sucker.fen(), side=victim, depth=depth
    )
    victim_sucker_win = _eval_fen_for_side(
        db, evaluator, after_sucker.fen(), side=victim, depth=depth
    )
    if victim_best_win - victim_sucker_win < TRAP_PRACTICAL_MIN_LOSS_WIN_PCT:
        return False

    ref_moves = trap.get("refutation_moves")
    ref_board = after_sucker.copy()
    if isinstance(ref_moves, list) and ref_moves:
        for san in ref_moves:
            try:
                ref_board.push_san(str(san))
            except ValueError:
                return False
    else:
        # Evaluate remaining moves in the trap sequence after sucker_ply cleanly.
        if sucker_ply >= len(moves):
            return False
        ref_board = boards_after[-1]

    trapper_after_ref = _eval_fen_for_side(
        db, evaluator, ref_board.fen(), side=benefit, depth=depth
    )
    return trapper_after_ref >= TRAP_MIN_REFUTATION_WIN_PCT


def _normalize_primer_dict(
    db: Session,
    raw: dict[str, Any],
    *,
    evaluator: Evaluator | None,
    chooser: str,
) -> dict[str, Any]:
    """Sanitize primer lists and drop traps that fail Stockfish verification."""

    def _clean_str_list(val: Any) -> list[str]:
        return [str(x).strip() for x in (val or []) if str(x).strip()][:6]

    verified_traps: list[dict[str, Any]] = []
    dropped_traps = 0
    for trap in list(raw.get("traps") or [])[:MAX_PRIMER_TRAPS]:
        if not isinstance(trap, dict):
            continue
        if evaluator is not None and _verify_trap_with_stockfish(
            db, trap, evaluator=evaluator, default_chooser=chooser
        ):
            verified_traps.append(
                {
                    "name": str(trap.get("name") or "Opening trap").strip(),
                    "moves": [str(m) for m in trap.get("moves", [])],
                    "explanation": str(trap.get("explanation") or "").strip(),
                }
            )
        else:
            dropped_traps += 1

    return {
        "ideas": _clean_str_list(raw.get("ideas")),
        "plans": _clean_str_list(raw.get("plans")),
        "structures": _clean_str_list(raw.get("structures")),
        "mistakes": _clean_str_list(raw.get("mistakes")),
        "traps": verified_traps,
        "dropped_unverified_traps": dropped_traps,
    }


def _build_primer_messages(
    entry: OpeningsCatalog,
    eco_samples: list[dict[str, str]],
) -> list[dict[str, str]]:
    system_prompt = (
        "You are a concise, precise chess coach writing structured JSON opening primers "
        "for club and blitz players. Output ONLY strict valid JSON with keys: "
        "ideas, plans, structures, mistakes, traps. Keep traps empty or <= 3 entries, "
        "each with legal SAN moves from move 1 (name, moves, sucker_ply, refutation_moves, explanation). "
        "Never invent illegal moves or use exclamation marks."
    )
    user_payload = {
        "family": entry.name,
        "eco_range": entry.eco_range,
        "chooser": entry.chooser,
        "tags": {
            "theory": entry.theory,
            "style": entry.style,
            "level": entry.level,
        },
        "entry_pgn": entry.entry_pgn,
        "entry_moves": parse_pgn_sans(entry.entry_pgn),
        "sample_eco_lines": eco_samples,
        "schema": {
            "ideas": ["string (3-4 core positional/tactical ideas)"],
            "plans": ["string (2-3 concrete middlegame plans)"],
            "structures": ["string (1-2 pawn structure summaries)"],
            "mistakes": ["string (2-3 common blitz errors)"],
            "traps": [
                {
                    "name": "string",
                    "moves": ["e4", "e5"],
                    "sucker_ply": 6,
                    "refutation_moves": ["..."],
                    "explanation": "string",
                }
            ],
        },
    }
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(user_payload)},
    ]


def parse_stored_primer(entry: OpeningsCatalog) -> dict[str, Any] | None:
    if not entry.primer_json:
        return None
    try:
        parsed = json.loads(entry.primer_json)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def generate_or_get_primer(
    db: Session,
    family_id: str,
    *,
    force: bool = False,
    settings: Settings | None = None,
    gateway: LlmGateway | None = None,
    evaluator: Evaluator | None = None,
) -> PrimerGenerationResult:
    """Return cached primer or lazily generate & cache one via the LLM gateway."""
    entry = db.get(OpeningsCatalog, family_id)
    if entry is None:
        raise ValueError(f"Catalog family '{family_id}' not found.")

    existing = parse_stored_primer(entry)
    if existing is not None and not force:
        return PrimerGenerationResult(
            family_id=entry.family_id,
            primer_status=entry.primer_status,
            reviewed=entry.primer_status == "reviewed",
            cached=True,
            status="ok",
            message=None,
            provider=entry.primer_provider,
            model=entry.primer_model,
            primer=existing,
        )

    app_settings = settings or get_settings()
    gw = gateway or LlmGateway(settings=app_settings)
    if not gw.has_configured_provider():
        return PrimerGenerationResult(
            family_id=entry.family_id,
            primer_status=entry.primer_status,
            reviewed=entry.primer_status == "reviewed",
            cached=False,
            status="unavailable",
            message="No LLM provider configured. Showing ECO lines and variation explorer.",
            provider=None,
            model=None,
            primer=existing,
        )

    # Respect daily cap cleanly using llm_usage table.
    day_str = utc_day_str()
    total_today = sum(
        int(row.requests)
        for row in db.scalars(select(LlmUsage).where(LlmUsage.date == day_str)).all()
    )
    cap = max(DEFAULT_PRIMER_DAILY_LIMIT, app_settings.ask_daily_limit)
    if cap > 0 and total_today >= cap:
        return PrimerGenerationResult(
            family_id=entry.family_id,
            primer_status=entry.primer_status,
            reviewed=entry.primer_status == "reviewed",
            cached=False,
            status="unavailable",
            message=f"Daily LLM request cap ({cap}) reached; try again tomorrow.",
            provider=None,
            model=None,
            primer=existing,
        )

    eco_rows = list(
        db.scalars(
            select(Eco)
            .join(OpeningsCatalogEco, OpeningsCatalogEco.epd == Eco.epd)
            .where(OpeningsCatalogEco.family_id == family_id)
            .order_by(Eco.code.asc(), Eco.name.asc())
            .limit(12)
        ).all()
    )
    samples = [{"eco": r.code, "name": r.name, "pgn": r.pgn} for r in eco_rows]
    messages = _build_primer_messages(entry, samples)

    completion = gw.complete_json(db, messages, validate_fn=validate_primer_payload)
    if completion is None:
        return PrimerGenerationResult(
            family_id=entry.family_id,
            primer_status=entry.primer_status,
            reviewed=entry.primer_status == "reviewed",
            cached=False,
            status="unavailable",
            message="Could not generate a validated primer from configured LLM providers.",
            provider=None,
            model=None,
            primer=existing,
        )

    local_eval: Evaluator | None = evaluator
    owns_eval = False
    if (
        local_eval is None
        and app_settings.resolved_engine_mode == "native"
        and app_settings.stockfish_path
    ):
        try:
            local_eval = StockfishEvaluator(
                app_settings.stockfish_path,
                threads=app_settings.engine_threads,
                hash_mb=app_settings.engine_hash_mb,
            )
            owns_eval = True
        except StockfishError:
            local_eval = None

    try:
        normalized = _normalize_primer_dict(
            db,
            completion.data,
            evaluator=local_eval,
            chooser=entry.chooser,
        )
    finally:
        if owns_eval and local_eval is not None:
            local_eval.close()

    entry.primer_status = "draft"
    entry.primer_json = json.dumps(normalized)
    entry.primer_provider = completion.provider
    entry.primer_model = completion.model
    db.commit()

    return PrimerGenerationResult(
        family_id=entry.family_id,
        primer_status=entry.primer_status,
        reviewed=False,
        cached=False,
        status="ok",
        message=None,
        provider=completion.provider,
        model=completion.model,
        primer=normalized,
    )
