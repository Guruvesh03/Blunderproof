"""Validate that every chess move mentioned in LLM output is legal or in the supplied line."""

import re

import chess

_CASTLING_RE = re.compile(r"(?<![A-Za-z0-9])(O-O-O|O-O|0-0-0|0-0)(?![A-Za-z0-9])")
_PIECE_MOVE_RE = re.compile(
    r"(?<![A-Za-z0-9])([KQRBN][a-h]?[1-8]?x?[a-z][0-9]+(?:=[QRBN])?[+#]?)(?![A-Za-z0-9])"
)
_PAWN_CAPTURE_RE = re.compile(
    r"(?<![A-Za-z0-9])([a-h]x[a-h][1-8](?:=[QRBN])?[+#]?)(?![A-Za-z0-9])"
)
_PAWN_PROMO_RE = re.compile(
    r"(?<![A-Za-z0-9])([a-h][18]=[QRBN][+#]?)(?![A-Za-z0-9])"
)
_NUMBERED_PAWN_RE = re.compile(
    r"\b\d+\.(?:\.\.)?\s*([a-h][1-8][+#]?)(?![A-Za-z0-9])"
)
_VERB_PAWN_RE = re.compile(
    r"\b(?:play|played|playing|prefer|prefers|preferred|try|trying|instead of|move|push|pushed)\s+"
    r"([a-h][1-8][+#]?)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_UCI_MOVE_RE = re.compile(r"\b([a-h][1-8][a-h][1-8][qrbn]?)\b")


def _normalize_san(san: str) -> str:
    norm = san.strip().rstrip("+#?!")
    if norm == "0-0-0":
        return "O-O-O"
    if norm == "0-0":
        return "O-O"
    return norm


def build_allowed_moves_for_position(
    fen_before: str,
    *,
    played_uci: str | None = None,
    extra_lines_ucis: list[list[str]] | None = None,
) -> set[str]:
    """Collect normalized SAN and UCI move tokens legal in the position or supplied lines."""
    allowed: set[str] = set()
    board_before = chess.Board(fen_before)

    for mv in board_before.legal_moves:
        allowed.add(_normalize_san(board_before.san(mv)))
        allowed.add(mv.uci())

    board_after: chess.Board | None = None
    if played_uci:
        try:
            played_mv = chess.Move.from_uci(played_uci)
            if played_mv in board_before.legal_moves:
                board_after = board_before.copy()
                board_after.push(played_mv)
                for mv in board_after.legal_moves:
                    allowed.add(_normalize_san(board_after.san(mv)))
                    allowed.add(mv.uci())
        except ValueError:
            pass

    for line in extra_lines_ucis or []:
        for start_board in (board_before, board_after):
            if start_board is None:
                continue
            sim = start_board.copy()
            for uci in line:
                try:
                    mv = chess.Move.from_uci(uci)
                except ValueError:
                    break
                if mv not in sim.legal_moves:
                    break
                allowed.add(_normalize_san(sim.san(mv)))
                allowed.add(mv.uci())
                sim.push(mv)

    return allowed


def extract_move_mentions(text: str) -> list[str]:
    """Extract SAN and UCI move tokens from free-form coach text."""
    mentions: list[str] = []
    for pattern in (
        _CASTLING_RE,
        _PIECE_MOVE_RE,
        _PAWN_CAPTURE_RE,
        _PAWN_PROMO_RE,
        _NUMBERED_PAWN_RE,
        _VERB_PAWN_RE,
        _UCI_MOVE_RE,
    ):
        for match in pattern.finditer(text):
            mentions.append(match.group(1))
    return mentions


def validate_text_moves(text: str, allowed_moves: set[str]) -> bool:
    """Return True iff every move mentioned in `text` belongs to `allowed_moves`."""
    if not text or not text.strip():
        return False
    for raw_tok in extract_move_mentions(text):
        norm = _normalize_san(raw_tok)
        if norm not in allowed_moves and raw_tok not in allowed_moves:
            return False
    return True
