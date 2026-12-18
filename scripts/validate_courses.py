"""Validate Opening Academy course JSON files against schema, legality, and Stockfish."""

import argparse
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.logging import configure_logging  # noqa: E402
from app.db.session import get_session_factory, run_migrations  # noqa: E402
from app.engine.stockfish import StockfishError, StockfishEvaluator  # noqa: E402
from app.openings.pipeline import validate_courses_batch  # noqa: E402


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python scripts/validate_courses.py",
        description="Validate course schema, SAN legality, move notes, traps, and main lines",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--only", type=str, help="Validate only data/openings/<id>.json")
    group.add_argument("--all", action="store_true", help="Validate all *.json courses (default)")
    parser.add_argument(
        "--depth",
        type=int,
        default=12,
        help="Stockfish search depth for main lines and traps (default: 12)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    configure_logging(settings.log_level)
    args = _build_parser().parse_args(argv)

    run_migrations()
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
            results = validate_courses_batch(
                db,
                evaluator,
                only_id=args.only,
                depth=args.depth,
            )
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        evaluator.close()

    failed = 0
    for item in results:
        if item["valid"]:
            print(f"[PASS] {item['id']} ({item['checked_lines']} lines)")
        else:
            failed += 1
            print(f"[FAIL] {item['id']} ({item['checked_lines']} lines):")
            for err in item["errors"]:
                print(f"  - {err}")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
