"""Generate draft Opening Academy JSON courses from data/openings/repertoire.yml."""

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_session_factory, run_migrations
from app.openings.pipeline import run_generation_batch


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python scripts/generate_course.py",
        description="Generate Opening Academy draft JSON courses using ECO + LLM gateway",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--only", type=str, help="Generate only the specified course id")
    group.add_argument(
        "--all", action="store_true", help="Generate all entries from repertoire.yml"
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=2.0,
        help="Seconds to pause between LLM calls (default: 2.0)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Ignore cached data/openings/_raw/<id>.json outputs and re-query the LLM",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    configure_logging(settings.log_level)
    args = _build_parser().parse_args(argv)

    run_migrations()
    with get_session_factory()() as db:
        try:
            results = run_generation_batch(
                db,
                only_id=None if args.all else args.only,
                sleep_seconds=max(0.0, args.sleep),
                force=args.force,
                env_settings=settings,
            )
        except (FileNotFoundError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            return 1

    failures = 0
    for item in results:
        status = item["status"]
        if status == "failed":
            failures += 1
            print(
                f"[FAIL] {item['id']}: {item.get('error', 'unknown error')}",
                file=sys.stderr,
            )
        else:
            print(f"[{status.upper()}] {item['id']} -> {item.get('path')}")

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
