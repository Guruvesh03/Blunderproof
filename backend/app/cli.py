"""Command-line interface for migrations, sync, PGN import, ECO load, doctor, and analysis."""

import argparse
import json
from pathlib import Path
import sys
import time

import chess

from app.analysis.service import analyze_game, reclassify_game
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.settings_store import read_runtime_settings
from app.db.session import get_session_factory, run_migrations
from app.demo import DEFAULT_DEMO_DB, DEFAULT_DEMO_DIR, export_analysis, seed_demo
from app.drills.service import generate_drills
from app.engine.stockfish import StockfishError, StockfishEvaluator
from app.fetcher.chesscom import ChessComError, ChessComFetcher
from app.fetcher.ingest import ingest_pgn
from app.fetcher.service import sync_chesscom_account
from app.openings.catalog import build_catalog
from app.openings.eco import load_eco_directory, rebook_games
from app.openings.pipeline import mark_course_reviewed

_MIDDLEGAME_BENCH_FEN = "r1bq1rk1/2p1bppp/p1np1n2/1p2p3/4P3/1BP2N2/PP1P1PPP/RNBQR1K1 w - - 2 9"


def _format_eval(cp: int | None, mate: int | None) -> str:
    if mate is not None:
        return f"#{mate}"
    if cp is not None:
        return f"{cp / 100:+.2f}"
    return "-"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="Blunderproof backend CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("migrate", help="Apply Alembic database migrations to head")

    sync_cmd = sub.add_parser("sync", help="Fetch recent qualifying games from Chess.com")
    sync_cmd.add_argument("--username", type=str, default=None, help="Override Chess.com username")
    sync_cmd.add_argument("--limit", type=int, default=None, help="Max qualifying games to collect")
    sync_cmd.add_argument("--time-class", type=str, default=None, help="Time class (e.g. blitz)")

    import_cmd = sub.add_parser("import-pgn", help="Import games from a local PGN file")
    import_cmd.add_argument("file", type=Path, help="Path to a .pgn file")
    import_cmd.add_argument(
        "--username",
        type=str,
        default=None,
        help="Your username for perspective detection",
    )

    eco_cmd = sub.add_parser("load-eco", help="Load Lichess ECO TSV files into the eco table")
    eco_cmd.add_argument(
        "--dir",
        type=Path,
        default=None,
        help="Directory containing a.tsv..e.tsv (defaults to data/eco/)",
    )

    sub.add_parser("doctor", help="Check Stockfish binary and run depth 14 benchmark")

    analyze_cmd = sub.add_parser("analyze", help="Analyze a stored game with Stockfish")
    analyze_cmd.add_argument(
        "--game", type=int, required=True, help="Database ID of game to analyze"
    )
    analyze_cmd.add_argument(
        "--depth", type=int, default=None, help="Search depth (default ENGINE_DEPTH)"
    )
    analyze_cmd.add_argument("--quick", action="store_true", help="Use quick depth 10")

    reclassify_cmd = sub.add_parser(
        "reclassify",
        help="Recompute classifications, facts, taxonomy, and templates without running Stockfish",
    )
    reclassify_cmd.add_argument(
        "--game",
        type=int,
        required=True,
        help="Database ID of game to reclassify",
    )

    sub.add_parser(
        "generate-drills",
        help="Generate deduplicated drills from analyzed mistakes, blunders, and missed wins",
    )

    rebook_cmd = sub.add_parser(
        "rebook",
        help="Recompute is_book and opening names for stored games without running Stockfish",
    )
    rebook_group = rebook_cmd.add_mutually_exclusive_group(required=True)
    rebook_group.add_argument("--all", action="store_true", help="Rebook all stored games")
    rebook_group.add_argument("--game", type=int, help="Database ID of a single game")

    review_cmd = sub.add_parser(
        "review-course",
        help="Mark an Opening Academy course JSON as reviewed=true",
    )
    review_cmd.add_argument("course_id", type=str, help="Course ID to mark reviewed")

    sub.add_parser(
        "build-catalog",
        help="Group ECO rows into openings_catalog and openings_catalog_eco cleanly",
    )

    export_cmd = sub.add_parser(
        "export-analysis",
        help="Export recent analyzed games and cached evals to a compressed demo bundle",
    )
    export_cmd.add_argument("--limit", type=int, default=20, help="Max analyzed games to export")
    export_cmd.add_argument(
        "--anonymize", action="store_true", help="Replace usernames and remove URLs"
    )
    export_cmd.add_argument(
        "--out", type=Path, default=DEFAULT_DEMO_DIR, help="Output directory (default demo/)"
    )

    seed_cmd = sub.add_parser(
        "seed-demo",
        help="Seed a Stockfish-free demo SQLite database from demo/",
    )
    seed_cmd.add_argument(
        "--db", type=Path, default=DEFAULT_DEMO_DB, help="Target SQLite path (default data/demo.db)"
    )
    seed_cmd.add_argument(
        "--dir", type=Path, default=DEFAULT_DEMO_DIR, help="Demo bundle directory (default demo/)"
    )

    return parser


def _run_doctor() -> int:
    settings = get_settings()
    try:
        evaluator = StockfishEvaluator(
            settings.stockfish_path,
            threads=settings.engine_threads,
            hash_mb=settings.engine_hash_mb,
        )
    except StockfishError as exc:
        print(f"Stockfish check failed: {exc}", file=sys.stderr)
        return 1

    try:
        print(f"Stockfish binary : {evaluator.binary_path}")
        print(f"Stockfish version: {evaluator.version}")
        print(f"Threads          : {evaluator.threads}")
        print(f"Hash (MB)        : {evaluator.hash_mb}")

        bench_positions = [
            ("Start position", chess.STARTING_FEN),
            ("Middlegame", _MIDDLEGAME_BENCH_FEN),
        ]
        for label, fen in bench_positions:
            t0 = time.perf_counter()
            lines = evaluator.evaluate(fen, depth=14, multipv=3)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            top = lines[0] if lines else None
            eval_str = _format_eval(top.cp, top.mate) if top else "-"
            best = top.move_uci if top else "-"
            print(f"{label:15s}: {elapsed_ms:7.1f} ms | depth=14 | best={best} | eval={eval_str}")
    except StockfishError as exc:
        print(f"Stockfish benchmark failed: {exc}", file=sys.stderr)
        return 1
    finally:
        evaluator.close()

    return 0


def _run_analyze(game_id: int, depth: int) -> int:
    settings = get_settings()
    try:
        evaluator = StockfishEvaluator(
            settings.stockfish_path,
            threads=settings.engine_threads,
            hash_mb=settings.engine_hash_mb,
        )
    except StockfishError as exc:
        print(f"Cannot start Stockfish: {exc}", file=sys.stderr)
        return 1

    try:
        with get_session_factory()() as db:
            game = analyze_game(db, game_id, evaluator, depth=depth, multipv=3)
            print(
                f"Game #{game.id} | ECO={game.eco or '-'} | Opening={game.opening_name or '-'} "
                f"| Status={game.analysis_status} | Depth={depth}"
            )
            if game.accuracy_me is not None or game.accuracy_opp is not None:
                print(
                    f"Accuracy: me={game.accuracy_me if game.accuracy_me is not None else '-'}% "
                    f"opp={game.accuracy_opp if game.accuracy_opp is not None else '-'}%"
                )
            header = (
                f"{'Ply':>3}  {'Col':<5}  {'Move':<7}  {'Best':<7}  "
                f"{'Eval':>7}  {'Win%':>6}  {'Acc':>6}  {'Class':<11}  {'Phase':<10}  {'Book'}"
            )
            print(header)
            print("-" * len(header))
            for m in sorted(game.moves, key=lambda x: x.ply):
                eval_str = _format_eval(m.eval_after_cp, m.mate_after)
                win_str = f"{m.win_pct_after:.1f}" if m.win_pct_after is not None else "-"
                acc_str = f"{m.accuracy:.1f}" if m.accuracy is not None else "-"
                print(
                    f"{m.ply:>3}  {m.color:<5}  {m.san:<7}  {(m.best_san or '-'):<7}  "
                    f"{eval_str:>7}  {win_str:>6}  {acc_str:>6}  "
                    f"{(m.classification or '-'):<11}  {(m.phase or '-'):<10}  {str(m.is_book)}"
                )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        evaluator.close()

    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    settings = get_settings()
    configure_logging(settings.log_level)
    args = _build_parser().parse_args(argv)

    if args.command == "migrate":
        run_migrations()
        print("Migrations applied successfully.")
        return 0

    if args.command == "sync":
        with (
            get_session_factory()() as db,
            ChessComFetcher(user_agent=settings.chesscom_user_agent) as fetcher,
        ):
            try:
                res = sync_chesscom_account(
                    db,
                    settings,
                    fetcher,
                    username=args.username,
                    limit=args.limit,
                    time_class=args.time_class,
                )
            except ChessComError as exc:
                print(f"Sync failed: {exc}", file=sys.stderr)
                return 1
        print(
            json.dumps(
                {
                    "imported": res.imported,
                    "duplicates": res.duplicates,
                    "skipped": res.skipped,
                    "skipped_reasons": res.skipped_reasons,
                    "game_ids": res.game_ids,
                },
                indent=2,
            )
        )
        return 0

    if args.command == "import-pgn":
        pgn_path: Path = args.file
        if not pgn_path.is_file():
            print(f"PGN file not found: {pgn_path}", file=sys.stderr)
            return 1
        pgn_text = pgn_path.read_text(encoding="utf-8")
        with get_session_factory()() as db:
            runtime = read_runtime_settings(db, settings)
            username = args.username if args.username is not None else runtime.username
            res = ingest_pgn(db, pgn_text, my_username=username)
        print(
            json.dumps(
                {
                    "imported": res.imported,
                    "duplicates": res.duplicates,
                    "skipped": res.skipped,
                    "skipped_reasons": res.skipped_reasons,
                    "game_ids": res.game_ids,
                },
                indent=2,
            )
        )
        return 0

    if args.command == "load-eco":
        try:
            with get_session_factory()() as db:
                count = load_eco_directory(db, eco_dir=args.dir)
        except FileNotFoundError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(f"Loaded {count} ECO positions.")
        return 0

    if args.command == "doctor":
        return _run_doctor()

    if args.command == "analyze":
        depth = 10 if args.quick else (args.depth or settings.engine_depth)
        return _run_analyze(args.game, depth)

    if args.command == "reclassify":
        try:
            with get_session_factory()() as db:
                game = reclassify_game(db, args.game)
                categorized = sum(1 for m in game.moves if m.blunder_category)
                print(
                    f"Reclassified game #{game.id} ({len(game.moves)} moves, "
                    f"{categorized} categorized errors)."
                )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        return 0

    if args.command == "generate-drills":
        with get_session_factory()() as db:
            summary = generate_drills(db)
        print(json.dumps(summary, indent=2))
        return 0

    if args.command == "rebook":
        try:
            with get_session_factory()() as db:
                summary = rebook_games(db, game_id=None if args.all else args.game)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(json.dumps(summary, indent=2))
        return 0

    if args.command == "review-course":
        try:
            updated_path = mark_course_reviewed(args.course_id)
        except (FileNotFoundError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(f"Marked '{args.course_id}' reviewed=true in {updated_path}.")
        return 0

    if args.command == "build-catalog":
        try:
            with get_session_factory()() as db:
                result = build_catalog(db)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(
            f"Built catalog: {result.families_count} families "
            f"({result.curated_count} curated, {result.derived_count} derived), "
            f"{result.links_count} ECO links."
        )
        if result.unmatched_seeds:
            print("Unmatched seed rows:")
            for name in result.unmatched_seeds:
                print(f"  - {name}")
        else:
            print("All seed rows matched.")
        return 0

    if args.command == "export-analysis":
        try:
            with get_session_factory()() as db:
                manifest = export_analysis(
                    db,
                    limit=args.limit,
                    anonymize=args.anonymize,
                    out_dir=args.out,
                )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(json.dumps(manifest, indent=2))
        return 0

    if args.command == "seed-demo":
        try:
            summary = seed_demo(demo_dir=args.dir, db_path=args.db)
        except (FileNotFoundError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(json.dumps(summary, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
