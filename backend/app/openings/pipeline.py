"""Opening course generation and Stockfish-backed validation pipeline."""

from datetime import UTC, datetime
import json
import logging
from pathlib import Path
import time
from typing import Any

import chess
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
import yaml

from app.analysis.classify import eval_to_mover_win_pct
from app.core.config import PROJECT_ROOT, Settings, get_settings
from app.db.models import Eco
from app.engine.base import Evaluator
from app.engine.cache import evaluate_with_cache
from app.llm.client import LlmGateway
from app.openings.eco import parse_eco_tsv
from app.openings.schema import OpeningCourse, ValidationReport

logger = logging.getLogger(__name__)

TRAP_MIN_SUCKER_LOSS_WIN_PCT = 15.0
TRAP_PRACTICAL_MIN_LOSS_WIN_PCT = 8.0
TRAP_MIN_REFUTATION_WIN_PCT = 60.0
MAIN_LINE_MIN_WIN_PCT = 40.0
MAIN_LINE_MAX_WIN_PCT = 60.0


class RepertoireEntry(BaseModel):
    """One course specification inside data/openings/repertoire.yml."""

    id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    side: str = Field(..., pattern="^(white|black)$")
    eco: list[str] = Field(default_factory=list)
    prefix: list[str] = Field(default_factory=list)
    kind: str | None = None
    notes: str | None = None


def default_openings_dir() -> Path:
    return PROJECT_ROOT / "data" / "openings"


def default_repertoire_path() -> Path:
    return default_openings_dir() / "repertoire.yml"


def default_raw_cache_dir() -> Path:
    return default_openings_dir() / "_raw"


def load_repertoire(path: Path | None = None) -> list[RepertoireEntry]:
    """Load and validate data/openings/repertoire.yml."""
    target = path or default_repertoire_path()
    if not target.is_file():
        raise FileNotFoundError(f"Repertoire file not found: {target}")
    raw = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    items = raw.get("courses") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ValueError(f"Invalid repertoire format in {target}")
    return [RepertoireEntry.model_validate(item) for item in items]


def _pgn_tokens_to_sans(pgn_text: str) -> list[str]:
    sans: list[str] = []
    board = chess.Board()
    for tok in pgn_text.strip().split():
        if tok.endswith(".") or tok in ("*", "1-0", "0-1", "1/2-1/2"):
            continue
        try:
            mv = board.push_san(tok)
            sans.append(board.san(mv) if False else mv_san_safe(tok, mv, board))
        except ValueError:
            break
    return sans


def mv_san_safe(tok: str, mv: chess.Move, board_after: chess.Board) -> str:
    """Preserve normalized SAN token cleanly."""
    return tok


def extract_canonical_eco_lines(
    db: Session,
    entry: RepertoireEntry,
    *,
    eco_dir: Path | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Collect matching ECO lines from the eco DB table or fallback TSV files."""
    candidates: list[tuple[str, str, list[str]]] = []

    eco_rows = list(db.scalars(select(Eco)).all())
    if eco_rows:
        for row in eco_rows:
            sans = _pgn_tokens_to_sans(row.pgn)
            candidates.append((row.code, row.name, sans))
    else:
        target_eco_dir = eco_dir or (PROJECT_ROOT / "data" / "eco")
        if target_eco_dir.exists():
            for tsv_path in sorted(target_eco_dir.glob("*.tsv")):
                for code, name, pgn, _ in parse_eco_tsv(tsv_path):
                    candidates.append((code, name, _pgn_tokens_to_sans(pgn)))

    target_ecos = {c.strip().upper() for c in entry.eco if c.strip()}
    prefix = [m.strip() for m in entry.prefix if m.strip()]

    matched: list[dict[str, Any]] = []
    seen_lines: set[tuple[str, ...]] = set()

    for code, name, sans in candidates:
        if len(sans) < 2:
            continue
        eco_ok = bool(target_ecos and code.upper() in target_ecos)
        prefix_ok = bool(prefix and len(sans) >= len(prefix) and sans[: len(prefix)] == prefix)
        if not (eco_ok or prefix_ok):
            continue
        key = tuple(sans)
        if key in seen_lines:
            continue
        seen_lines.add(key)
        matched.append({"eco": code, "name": name, "moves": sans})
        if len(matched) >= limit:
            break

    if not matched and prefix:
        matched.append(
            {
                "eco": entry.eco[0] if entry.eco else "",
                "name": entry.title,
                "moves": prefix,
            }
        )
    return matched


def build_course_generation_messages(
    entry: RepertoireEntry,
    canonical_lines: list[dict[str, Any]],
) -> list[dict[str, str]]:
    """Build strict JSON messages for LlmGateway to draft an OpeningCourse payload."""
    system_prompt = (
        "You are a concise chess opening coach writing structured course JSON. "
        "Output ONLY valid JSON matching the requested schema. "
        "Use standard chess SAN moves (e.g. e4, Nf3, O-O, Qxd5, Nd5#) and verify every move "
        "in every line is legal in sequence from move 1. Do not use exclamation marks."
    )

    user_payload = {
        "task": "Draft a concise, blitz-practical chess opening course in strict JSON.",
        "course_spec": entry.model_dump(),
        "canonical_eco_lines": canonical_lines,
        "required_json_keys": {
            "summary": "string (1-2 plain sentences)",
            "ideas": ["string (3-4 core ideas)"],
            "plans": ["string (2-3 concrete middlegame plans)"],
            "structures": [{"name": "string", "description": "string"}],
            "mistakes_to_avoid": ["string (2-4 blitz mistakes)"],
            "lines": [
                {
                    "id": "kebab-case string unique inside course",
                    "name": "string",
                    "kind": "main | variation | deviation | trap (include at least 1 main, 1+ variation/deviation, and 1 trap)",
                    "moves": [
                        "valid sequential SAN moves starting from ply 1 (6-14 plies for main lines)"
                    ],
                    "notes": [
                        {"ply": "1-based integer within moves length", "text": "concise move note"}
                    ],
                    "side_to_benefit": "white | black",
                    "trap": "null for non-traps; for kind='trap': {bait_ply: int, sucker_ply: int, refutation_moves: [SAN strings immediately continuing after moves[:sucker_ply]]}",
                }
            ],
        },
    }

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(user_payload)},
    ]


def _normalize_llm_course_data(
    entry: RepertoireEntry,
    data: dict[str, Any],
) -> dict[str, Any]:
    """Assemble OpeningCourse dict from LLM JSON keeping reviewed=False and validated=False."""
    return {
        "id": entry.id,
        "title": entry.title,
        "side": entry.side,
        "eco": entry.eco,
        "summary": str(data.get("summary") or f"Study guide for {entry.title}.").strip(),
        "ideas": [str(x) for x in (data.get("ideas") or []) if str(x).strip()],
        "plans": [str(x) for x in (data.get("plans") or []) if str(x).strip()],
        "structures": data.get("structures") or [],
        "mistakes_to_avoid": [
            str(x) for x in (data.get("mistakes_to_avoid") or []) if str(x).strip()
        ],
        "lines": data.get("lines") or [],
        "reviewed": False,
        "validated": False,
        "validation_report": None,
    }


def generate_course_for_entry(
    db: Session,
    entry: RepertoireEntry,
    *,
    gateway: LlmGateway,
    openings_dir: Path | None = None,
    raw_cache_dir: Path | None = None,
    eco_dir: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Generate one course JSON (with _raw/ caching & safe resume) and return status."""
    out_dir = openings_dir or default_openings_dir()
    raw_dir = raw_cache_dir or default_raw_cache_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)

    raw_path = raw_dir / f"{entry.id}.json"
    out_path = out_dir / f"{entry.id}.json"

    cached_data: dict[str, Any] | None = None
    used_network = False

    if not force and raw_path.is_file():
        try:
            raw_obj = json.loads(raw_path.read_text(encoding="utf-8"))
            if isinstance(raw_obj, dict) and isinstance(raw_obj.get("data"), dict):
                cached_data = raw_obj["data"]
        except (json.JSONDecodeError, OSError):
            cached_data = None

    if cached_data is None:
        if not gateway.has_configured_provider():
            return {
                "id": entry.id,
                "status": "failed",
                "used_network": False,
                "error": "No LLM provider configured or ready.",
            }
        canonical = extract_canonical_eco_lines(db, entry, eco_dir=eco_dir)
        messages = build_course_generation_messages(entry, canonical)
        used_network = True
        completion = gateway.complete_json(
            db,
            messages,
            validate_fn=lambda d: isinstance(d.get("lines"), list) and len(d["lines"]) > 0,
        )
        if completion is None:
            return {
                "id": entry.id,
                "status": "failed",
                "used_network": True,
                "error": "LLM request failed or daily quota reached across configured providers.",
            }
        cached_data = completion.data
        raw_path.write_text(
            json.dumps(
                {
                    "id": entry.id,
                    "generated_at": datetime.now(UTC).isoformat(),
                    "provider": completion.provider,
                    "model": completion.model,
                    "data": cached_data,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        status = "generated"
    else:
        status = "cached"

    normalized = _normalize_llm_course_data(entry, cached_data)
    out_path.write_text(json.dumps(normalized, indent=2), encoding="utf-8")
    return {
        "id": entry.id,
        "status": status,
        "used_network": used_network,
        "path": str(out_path),
    }


def run_generation_batch(
    db: Session,
    *,
    only_id: str | None = None,
    repertoire_path: Path | None = None,
    openings_dir: Path | None = None,
    raw_cache_dir: Path | None = None,
    eco_dir: Path | None = None,
    sleep_seconds: float = 2.0,
    force: bool = False,
    gateway: LlmGateway | None = None,
    env_settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """Generate one or all courses from repertoire.yml with sleeping & safe resume."""
    entries = load_repertoire(repertoire_path)
    if only_id is not None:
        entries = [e for e in entries if e.id == only_id]
        if not entries:
            raise ValueError(f"Repertoire entry '{only_id}' not found.")

    gw = gateway or LlmGateway(settings=env_settings or get_settings(), timeout_s=35.0)
    results: list[dict[str, Any]] = []

    for idx, entry in enumerate(entries):
        res = generate_course_for_entry(
            db,
            entry,
            gateway=gw,
            openings_dir=openings_dir,
            raw_cache_dir=raw_cache_dir,
            eco_dir=eco_dir,
            force=force,
        )
        results.append(res)
        if res.get("used_network") and sleep_seconds > 0 and idx < len(entries) - 1:
            time.sleep(sleep_seconds)

    return results


def _eval_fen_for_side(
    db: Session,
    evaluator: Evaluator,
    fen: str,
    *,
    side: str,
    depth: int,
) -> float:
    board = chess.Board(fen)
    lines = evaluate_with_cache(db, evaluator, fen, depth=depth, multipv=1)
    if not lines:
        return 50.0
    top = lines[0]
    return eval_to_mover_win_pct(
        top.cp,
        top.mate,
        mover_color=side,
        turn_after_is_white=(board.turn == chess.WHITE),
    )


def validate_course_file_with_engine(
    db: Session,
    path: Path,
    evaluator: Evaluator,
    *,
    depth: int = 12,
) -> ValidationReport:
    """Run checks (a)-(f) on one course JSON, persisting validated + validation_report."""
    checked_at = datetime.now(UTC).isoformat()
    errors: list[str] = []

    try:
        raw_obj = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return ValidationReport(
            valid=False,
            checked_lines=0,
            errors=[f"Invalid JSON in {path.name}: {exc}"],
            checked_at=checked_at,
        )

    # (a) Schema check
    try:
        course = OpeningCourse.model_validate(raw_obj)
    except Exception as exc:
        errors.append(f"Schema validation failed: {exc}")
        report = ValidationReport(
            valid=False,
            checked_lines=len(raw_obj.get("lines", [])) if isinstance(raw_obj, dict) else 0,
            errors=errors,
            checked_at=checked_at,
        )
        if isinstance(raw_obj, dict):
            raw_obj["validated"] = False
            raw_obj["validation_report"] = report.model_dump()
            path.write_text(json.dumps(raw_obj, indent=2), encoding="utf-8")
        return report

    seen_ids: set[str] = set()
    for line in course.lines:
        if line.id in seen_ids:
            errors.append(f"Duplicate line id '{line.id}'.")
        seen_ids.add(line.id)

        # (c) Notes only reference existing plies
        for note in line.notes:
            if note.ply < 1 or note.ply > len(line.moves):
                errors.append(
                    f"Line '{line.id}': note ply {note.ply} outside range 1..{len(line.moves)}."
                )

        # (b) Every move legal in sequence
        board = chess.Board()
        boards_after_ply: list[chess.Board] = [board.copy()]
        move_failed = False
        for ply_idx, san in enumerate(line.moves, start=1):
            try:
                board.push_san(san)
                boards_after_ply.append(board.copy())
            except ValueError as exc:
                errors.append(f"Line '{line.id}': illegal move '{san}' at ply {ply_idx} ({exc}).")
                move_failed = True
                break

        if move_failed:
            continue

        # (d) Trap Stockfish validation
        if line.kind == "trap" or line.trap is not None:
            if line.trap is None:
                errors.append(f"Trap line '{line.id}' is missing trap metadata.")
                continue
            benefit = line.side_to_benefit or course.side
            victim = "black" if benefit == "white" else "white"

            before_sucker_board = boards_after_ply[line.trap.sucker_ply - 1]
            after_sucker_board = boards_after_ply[line.trap.sucker_ply]

            victim_best_win = _eval_fen_for_side(
                db, evaluator, before_sucker_board.fen(), side=victim, depth=depth
            )
            victim_sucker_win = _eval_fen_for_side(
                db, evaluator, after_sucker_board.fen(), side=victim, depth=depth
            )
            sucker_loss = victim_best_win - victim_sucker_win
            if sucker_loss >= TRAP_MIN_SUCKER_LOSS_WIN_PCT:
                line.trap.strength = "forced"
            elif sucker_loss >= TRAP_PRACTICAL_MIN_LOSS_WIN_PCT:
                line.trap.strength = "practical"
            else:
                line.trap.strength = None
                errors.append(
                    f"Trap '{line.id}': sucker move lost only {sucker_loss:.1f} win% "
                    f"(required >= {TRAP_PRACTICAL_MIN_LOSS_WIN_PCT:.0f}%)."
                )

            # Check trap refutation legality & advantage
            ref_board = after_sucker_board.copy()
            ref_ok = True
            for r_idx, ref_san in enumerate(line.trap.refutation_moves, start=1):
                try:
                    ref_board.push_san(ref_san)
                except ValueError as exc:
                    errors.append(
                        f"Trap '{line.id}': illegal refutation move '{ref_san}' at step {r_idx} ({exc})."
                    )
                    ref_ok = False
                    break
            if ref_ok:
                trapper_after_ref = _eval_fen_for_side(
                    db, evaluator, ref_board.fen(), side=benefit, depth=depth
                )
                if trapper_after_ref < TRAP_MIN_REFUTATION_WIN_PCT:
                    line.trap.strength = None
                    errors.append(
                        f"Trap '{line.id}': after refutation {benefit} has {trapper_after_ref:.1f} win% "
                        f"(expected >= {TRAP_MIN_REFUTATION_WIN_PCT:.0f}%)."
                    )

        # (e) Main line end evaluation stays within 40-60 win%
        if line.kind == "main":
            end_board = boards_after_ply[-1]
            eval_side = line.side_to_benefit or course.side
            end_win = _eval_fen_for_side(
                db, evaluator, end_board.fen(), side=eval_side, depth=depth
            )
            if not (MAIN_LINE_MIN_WIN_PCT <= end_win <= MAIN_LINE_MAX_WIN_PCT):
                errors.append(
                    f"Main line '{line.id}': end evaluation for {eval_side} is {end_win:.1f} win% "
                    f"(outside {MAIN_LINE_MIN_WIN_PCT:.0f}-{MAIN_LINE_MAX_WIN_PCT:.0f}%)."
                )

    report = ValidationReport(
        valid=len(errors) == 0,
        checked_lines=len(course.lines),
        errors=errors,
        checked_at=checked_at,
    )
    course.validated = report.valid
    course.validation_report = report
    path.write_text(json.dumps(course.model_dump(), indent=2), encoding="utf-8")
    return report


def validate_courses_batch(
    db: Session,
    evaluator: Evaluator,
    *,
    only_id: str | None = None,
    openings_dir: Path | None = None,
    depth: int = 12,
) -> list[dict[str, Any]]:
    """Validate one or all course JSON files in data/openings/."""
    target_dir = openings_dir or default_openings_dir()
    if only_id is not None:
        candidate = target_dir / f"{only_id}.json"
        if not candidate.is_file():
            raise FileNotFoundError(f"Course file not found: {candidate}")
        paths = [candidate]
    else:
        paths = sorted(target_dir.glob("*.json")) if target_dir.exists() else []

    summaries: list[dict[str, Any]] = []
    for path in paths:
        report = validate_course_file_with_engine(db, path, evaluator, depth=depth)
        summaries.append(
            {
                "id": path.stem,
                "path": str(path),
                "valid": report.valid,
                "checked_lines": report.checked_lines,
                "errors": report.errors,
            }
        )
    return summaries


def mark_course_reviewed(
    course_id: str,
    *,
    openings_dir: Path | None = None,
) -> Path:
    """Set reviewed=true on a course JSON file cleanly."""
    target_dir = openings_dir or default_openings_dir()
    direct = target_dir / f"{course_id}.json"
    candidate: Path | None = direct if direct.is_file() else None

    if candidate is None and target_dir.exists():
        for json_path in sorted(target_dir.glob("*.json")):
            try:
                raw = json.loads(json_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and raw.get("id") == course_id:
                    candidate = json_path
                    break
            except (json.JSONDecodeError, OSError):
                continue

    if candidate is None:
        raise FileNotFoundError(f"Course '{course_id}' not found in {target_dir}.")

    raw_obj = json.loads(candidate.read_text(encoding="utf-8"))
    course = OpeningCourse.model_validate(raw_obj)
    course.reviewed = True
    candidate.write_text(json.dumps(course.model_dump(), indent=2), encoding="utf-8")
    return candidate
