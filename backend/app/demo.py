"""Export anonymized analyzed games and seed a Stockfish-free demo database."""

from __future__ import annotations

import gzip
import io
import json
from pathlib import Path
import re
from typing import Any

import chess.pgn
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.analysis.service import (
    _apply_stage2_classification,
    _populate_moves_from_eval_map,
    apply_facts_and_templates,
)
from app.core.config import PROJECT_ROOT
from app.db.models import Explanation, Game, Move, Position
from app.db.session import create_db_engine, run_migrations
from app.drills.service import generate_drills
from app.engine.base import EvalLine
from app.openings.catalog import ensure_catalog_built
from app.openings.eco import ensure_eco_loaded

DEFAULT_DEMO_DIR = PROJECT_ROOT / "demo"
DEFAULT_DEMO_DB = PROJECT_ROOT / "data" / "demo.db"
DEMO_BUNDLE_NAME = "demo_games.json.gz"
DEMO_MANIFEST_NAME = "manifest.json"
MIN_EXPORT_GAMES = 12


def _replace_names(text: str | None, mapping: dict[str, str]) -> str | None:
    if not text:
        return text
    out = text
    for raw, replacement in sorted(mapping.items(), key=lambda kv: -len(kv[0])):
        if raw and len(raw) >= 2:
            out = re.sub(re.escape(raw), replacement, out, flags=re.IGNORECASE)
    return out


def _anonymize_pgn(pgn_text: str, my_color: str | None, name_map: dict[str, str]) -> str:
    parsed = chess.pgn.read_game(io.StringIO(pgn_text or ""))
    if parsed is None:
        return ""
    if my_color == "white":
        parsed.headers["White"] = "You"
        parsed.headers["Black"] = "Opponent"
    elif my_color == "black":
        parsed.headers["White"] = "Opponent"
        parsed.headers["Black"] = "You"
    else:
        parsed.headers["White"] = "Player A"
        parsed.headers["Black"] = "Player B"

    for tag in ("Link", "Site", "Event", "WhiteFideId", "BlackFideId", "Round"):
        if tag in parsed.headers:
            parsed.headers[tag] = "Demo" if tag in ("Site", "Event") else "-"
    for drop_tag in ("Link", "UTCDate", "UTCTime", "ECOUrl", "StartTime", "EndTime", "EndDate", "Date"):
        parsed.headers.pop(drop_tag, None)
    if "Termination" in parsed.headers:
        parsed.headers["Termination"] = _replace_names(parsed.headers["Termination"], name_map) or ""

    exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=True)
    text = parsed.accept(exporter).strip()
    return _replace_names(text, name_map) or ""


def export_analysis(
    db: Session,
    *,
    limit: int = 20,
    anonymize: bool = True,
    out_dir: Path = DEFAULT_DEMO_DIR,
) -> dict[str, Any]:
    """Export up to `limit` most recent analyzed games into a compressed demo bundle."""
    games = list(
        db.scalars(
            select(Game)
            .options(selectinload(Game.moves))
            .where(Game.analysis_status == "done")
            .order_by(Game.played_at.desc().nulls_last(), Game.id.desc())
            .limit(max(1, limit))
        ).all()
    )
    if len(games) < MIN_EXPORT_GAMES:
        raise ValueError(
            f"Found only {len(games)} analyzed game(s); at least {MIN_EXPORT_GAMES} are required for demo export. "
            "Run: python -m app.cli sync --limit 20  and analyze at least 12 games via the UI or python -m app.cli analyze --game <id>."
        )

    referenced_fens: set[str] = set()
    for game in games:
        for mv in game.moves:
            referenced_fens.add(mv.fen_before)
            referenced_fens.add(mv.fen_after)

    pos_rows = list(
        db.scalars(select(Position).where(Position.fen.in_(referenced_fens))).all()
    )
    if not pos_rows:
        raise ValueError(
            "No cached position evaluations found for the selected games. "
            "Re-analyze games with Stockfish before running export-analysis."
        )

    positions_payload: list[dict[str, Any]] = []
    for p in sorted(pos_rows, key=lambda r: (r.fen, r.depth)):
        try:
            lines = json.loads(p.multipv_json)
        except (json.JSONDecodeError, TypeError):
            continue
        positions_payload.append({"fen": p.fen, "depth": p.depth, "lines": lines})

    exported_games: list[dict[str, Any]] = []
    total_explanations = 0
    total_moves = 0

    for idx, game in enumerate(games, start=1):
        name_map: dict[str, str] = {}
        if anonymize:
            if game.my_username:
                name_map[game.my_username] = "You"
            if game.opponent_username:
                name_map[game.opponent_username] = "Opponent"

        demo_ext_id = f"demo-game-{idx:02d}"
        pgn_out = (
            _anonymize_pgn(game.pgn, game.my_color, name_map)
            if anonymize
            else game.pgn
        )

        moves_out: list[dict[str, Any]] = []
        for mv in sorted(game.moves, key=lambda m: m.ply):
            total_moves += 1
            moves_out.append(
                {
                    "ply": mv.ply,
                    "san": mv.san,
                    "uci": mv.uci,
                    "fen_before": mv.fen_before,
                    "fen_after": mv.fen_after,
                    "color": mv.color,
                    "clock_remaining_ms": mv.clock_remaining_ms,
                    "time_spent_ms": mv.time_spent_ms,
                    "expected_classification": mv.classification,
                    "expected_highlight": mv.highlight,
                }
            )

        expl_rows = list(
            db.scalars(
                select(Explanation)
                .where(Explanation.game_id == game.id)
                .order_by(Explanation.id.asc())
            ).all()
        )
        explanations_out: list[dict[str, Any]] = []
        for ex in expl_rows:
            total_explanations += 1
            clean_text = (
                _replace_names(ex.text, name_map) or ex.text
                if anonymize
                else ex.text
            )
            explanations_out.append(
                {
                    "ply": ex.ply,
                    "kind": ex.kind,
                    "provider": ex.provider,
                    "model": ex.model,
                    "prompt_version": ex.prompt_version,
                    "input_hash": f"demo-{demo_ext_id}-{ex.kind}-{ex.ply if ex.ply is not None else 'game'}-{len(explanations_out)}",
                    "text": clean_text,
                }
            )

        exported_games.append(
            {
                "external_id": demo_ext_id,
                "source": "pgn",
                "time_class": game.time_class,
                "time_control": game.time_control,
                "base_seconds": game.base_seconds,
                "increment": game.increment,
                "rated": game.rated,
                "my_color": game.my_color,
                "my_username": "You" if anonymize else game.my_username,
                "opponent_username": "Opponent" if anonymize else game.opponent_username,
                "my_rating": game.my_rating,
                "opponent_rating": game.opponent_rating,
                "result": game.result,
                "termination": (
                    _replace_names(game.termination, name_map) if anonymize else game.termination
                ),
                "eco": game.eco,
                "opening_name": game.opening_name,
                "pgn": pgn_out,
                "num_plies": game.num_plies,
                "moves": moves_out,
                "explanations": explanations_out,
            }
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = out_dir / DEMO_BUNDLE_NAME
    bundle = {
        "schema_version": 1,
        "anonymized": anonymize,
        "games": exported_games,
        "positions": positions_payload,
    }
    raw_bytes = json.dumps(bundle, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    with gzip.open(bundle_path, "wb", compresslevel=9) as fh:
        fh.write(raw_bytes)

    manifest = {
        "schema_version": 1,
        "anonymized": anonymize,
        "games_count": len(exported_games),
        "moves_count": total_moves,
        "positions_count": len(positions_payload),
        "explanations_count": total_explanations,
        "bundle_file": DEMO_BUNDLE_NAME,
        "bundle_bytes": bundle_path.stat().st_size,
    }
    manifest_path = out_dir / DEMO_MANIFEST_NAME
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def seed_demo(
    *,
    demo_dir: Path = DEFAULT_DEMO_DIR,
    db_path: Path = DEFAULT_DEMO_DB,
) -> dict[str, Any]:
    """Create/update a demo SQLite database using stored evaluations (no Stockfish required)."""
    bundle_path = demo_dir / DEMO_BUNDLE_NAME
    if not bundle_path.is_file():
        raise FileNotFoundError(
            f"Demo bundle not found at {bundle_path}. Run export-analysis first."
        )

    with gzip.open(bundle_path, "rb") as fh:
        bundle = json.loads(fh.read().decode("utf-8"))

    target_url = f"sqlite:///{db_path.resolve().as_posix()}"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    run_migrations(target_url)

    engine = create_db_engine(target_url)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    try:
        with factory() as db:
            ensure_eco_loaded(db)
            ensure_catalog_built(db)

            # Build best-depth eval map from bundle positions and cache into DB
            best_eval_by_fen: dict[str, tuple[int, list[EvalLine]]] = {}
            cached_added = 0
            for pos in bundle.get("positions", []):
                fen = str(pos["fen"])
                depth = int(pos["depth"])
                lines_raw = pos.get("lines") or []
                lines = [EvalLine.from_dict(item) for item in lines_raw]
                if db.get(Position, (fen, depth)) is None:
                    db.add(
                        Position(
                            fen=fen,
                            depth=depth,
                            multipv_json=json.dumps([ln.to_dict() for ln in lines]),
                        )
                    )
                    cached_added += 1
                prev = best_eval_by_fen.get(fen)
                if prev is None or depth >= prev[0]:
                    best_eval_by_fen[fen] = (depth, lines)
            db.flush()

            eval_map: dict[str, list[EvalLine]] = {
                fen: pair[1] for fen, pair in best_eval_by_fen.items()
            }

            imported = 0
            skipped = 0
            explanations_loaded = 0

            for gdata in bundle.get("games", []):
                ext_id = str(gdata["external_id"])
                existing = db.scalar(select(Game).where(Game.external_id == ext_id))
                if existing is not None:
                    skipped += 1
                    continue

                game = Game(
                    source=str(gdata.get("source") or "pgn"),
                    external_id=ext_id,
                    url=None,
                    time_class=gdata.get("time_class"),
                    time_control=gdata.get("time_control"),
                    base_seconds=gdata.get("base_seconds"),
                    increment=gdata.get("increment"),
                    rated=gdata.get("rated"),
                    my_color=gdata.get("my_color"),
                    my_username=gdata.get("my_username") or "You",
                    opponent_username=gdata.get("opponent_username") or "Opponent",
                    my_rating=gdata.get("my_rating"),
                    opponent_rating=gdata.get("opponent_rating"),
                    result=gdata.get("result"),
                    termination=gdata.get("termination"),
                    eco=gdata.get("eco"),
                    opening_name=gdata.get("opening_name"),
                    pgn=str(gdata.get("pgn") or ""),
                    num_plies=int(gdata.get("num_plies") or len(gdata.get("moves") or [])),
                    analysis_status="running",
                )
                db.add(game)
                db.flush()

                move_objs: list[Move] = []
                for mdata in gdata.get("moves", []):
                    mv = Move(
                        game_id=game.id,
                        ply=int(mdata["ply"]),
                        san=str(mdata["san"]),
                        uci=str(mdata["uci"]),
                        fen_before=str(mdata["fen_before"]),
                        fen_after=str(mdata["fen_after"]),
                        color=str(mdata["color"]),
                        clock_remaining_ms=mdata.get("clock_remaining_ms"),
                        time_spent_ms=mdata.get("time_spent_ms"),
                    )
                    db.add(mv)
                    move_objs.append(mv)
                db.flush()

                # Populate Stage 1 evals from bundle cache, then run pure Stage 2 (no Stockfish)
                _populate_moves_from_eval_map(move_objs, eval_map)
                _apply_stage2_classification(db, game, move_objs)
                apply_facts_and_templates(db, game, eval_map=eval_map)
                game.analysis_status = "done"

                for ex in gdata.get("explanations", []):
                    ihash = str(ex["input_hash"])
                    if db.scalar(select(Explanation.id).where(Explanation.input_hash == ihash)):
                        continue
                    db.add(
                        Explanation(
                            game_id=game.id,
                            ply=ex.get("ply"),
                            kind=str(ex["kind"]),
                            provider=ex.get("provider"),
                            model=ex.get("model"),
                            prompt_version=str(ex.get("prompt_version") or "v1"),
                            input_hash=ihash,
                            text=str(ex["text"]),
                        )
                    )
                    explanations_loaded += 1

                imported += 1

            db.commit()
            drill_summary = generate_drills(db)

        return {
            "db_path": str(db_path),
            "imported": imported,
            "skipped": skipped,
            "positions_cached": cached_added,
            "explanations_loaded": explanations_loaded,
            "drills_total": drill_summary["total_drills"],
        }
    finally:
        engine.dispose()
