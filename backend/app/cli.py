"""Command-line interface for database migrations, Chess.com sync, and PGN import."""

import argparse
import json
from pathlib import Path
import sys

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.settings_store import read_runtime_settings
from app.db.session import get_session_factory, run_migrations
from app.fetcher.chesscom import ChessComError, ChessComFetcher
from app.fetcher.ingest import ingest_pgn
from app.fetcher.service import sync_chesscom_account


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

    return parser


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
        with get_session_factory()() as db, ChessComFetcher(
            user_agent=settings.chesscom_user_agent
        ) as fetcher:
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

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
