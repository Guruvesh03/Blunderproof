"""ECO TSV loader, longest-match opening detection, and book-move detection."""

import csv
import io
import logging
from pathlib import Path
from typing import Sequence

import chess
import chess.pgn
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import PROJECT_ROOT
from app.db.models import Eco, Move

logger = logging.getLogger(__name__)


def fen_to_epd(fen: str) -> str:
    """Convert a full FEN string into its canonical python-chess EPD string."""
    return chess.Board(fen).epd()


def _epd_from_pgn_line(pgn_line: str) -> str | None:
    """Replay a short ECO PGN line and return the final board EPD."""
    tokens = pgn_line.strip().split()
    if not tokens:
        return None

    board = chess.Board()
    try:
        for tok in tokens:
            if tok.endswith(".") or tok in ("*", "1-0", "0-1", "1/2-1/2"):
                continue
            board.push_san(tok)
        return board.epd()
    except ValueError:
        game = chess.pgn.read_game(io.StringIO(pgn_line))
        if game is None:
            return None
        return game.end().board().epd()


def parse_eco_tsv(tsv_path: Path) -> list[tuple[str, str, str, str]]:
    """Parse one Lichess ECO TSV file into (code, name, pgn, epd) tuples."""
    rows: list[tuple[str, str, str, str]] = []
    with tsv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        for item in reader:
            code = (item.get("eco") or "").strip()
            name = (item.get("name") or "").strip()
            pgn = (item.get("pgn") or "").strip()
            if not (code and name and pgn):
                continue
            epd = (item.get("epd") or "").strip() or _epd_from_pgn_line(pgn)
            if not epd:
                continue
            rows.append((code, name, pgn, epd))
    return rows


def load_eco_directory(db: Session, eco_dir: Path | None = None) -> int:
    """Load all *.tsv ECO files from eco_dir into the eco table, replacing existing rows."""
    target_dir = eco_dir or (PROJECT_ROOT / "data" / "eco")
    tsv_files = sorted(target_dir.glob("*.tsv")) if target_dir.exists() else []
    if not tsv_files:
        raise FileNotFoundError(
            f"No ECO .tsv files found in {target_dir}. "
            "Run `python scripts/fetch_eco.py` first (or place a.tsv..e.tsv into data/eco/)."
        )

    deduped: dict[str, tuple[str, str, str]] = {}
    for tsv_path in tsv_files:
        for code, name, pgn, epd in parse_eco_tsv(tsv_path):
            if epd not in deduped:
                deduped[epd] = (code, name, pgn)

    db.execute(delete(Eco))
    batch = [
        Eco(code=code, name=name, pgn=pgn, epd=epd)
        for epd, (code, name, pgn) in deduped.items()
    ]
    db.add_all(batch)
    db.commit()
    logger.info("ECO positions loaded", extra={"count": len(batch), "files": len(tsv_files)})
    return len(batch)


def detect_opening_and_book(
    db: Session,
    moves: Sequence[Move],
) -> tuple[str | None, str | None, list[bool]]:
    """Detect longest matching ECO opening and contiguous book flags from ply 1."""
    if not moves:
        return None, None, []

    move_epds = [fen_to_epd(m.fen_after) for m in moves]
    unique_epds = list(set(move_epds))
    rows = db.execute(
        select(Eco.epd, Eco.code, Eco.name).where(Eco.epd.in_(unique_epds))
    ).all()
    eco_map: dict[str, tuple[str, str]] = {epd: (code, name) for epd, code, name in rows}

    on_book = True
    detected_eco: str | None = None
    detected_name: str | None = None
    book_flags: list[bool] = []

    for epd in move_epds:
        in_eco = epd in eco_map
        if in_eco:
            detected_eco, detected_name = eco_map[epd]
        if on_book and in_eco:
            book_flags.append(True)
        else:
            on_book = False
            book_flags.append(False)

    return detected_eco, detected_name, book_flags
