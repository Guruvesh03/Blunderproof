"""Variation tree builder and deterministic line hashing for Opening Catalog families."""

from __future__ import annotations

import hashlib
from typing import Any

import chess
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Eco, OpeningsCatalog, OpeningsCatalogEco
from app.openings.catalog import parse_pgn_sans


def line_id_hash(moves: list[str]) -> str:
    """Deterministic Leitner line_id key derived from the normalized SAN move sequence."""
    joined = " ".join(m.strip() for m in moves if m.strip())
    digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()[:24]
    return f"line:{digest}"


class _TrieNode:
    def __init__(self, ply: int, san: str, uci: str, fen: str, moves: list[str]) -> None:
        self.id = line_id_hash(moves)
        self.ply = ply
        self.san = san
        self.uci = uci
        self.fen = fen
        self.moves = moves
        self.eco_code: str | None = None
        self.eco_name: str | None = None
        self.line_count = 0
        self.children: dict[str, _TrieNode] = {}

    def to_dict(self) -> dict[str, Any]:
        ordered_children = sorted(
            self.children.values(),
            key=lambda node: (-node.line_count, node.san),
        )
        return {
            "id": self.id,
            "ply": self.ply,
            "san": self.san,
            "uci": self.uci,
            "fen": self.fen,
            "moves": self.moves,
            "eco_code": self.eco_code,
            "eco_name": self.eco_name,
            "line_count": self.line_count,
            "children": [child.to_dict() for child in ordered_children],
        }


def build_family_tree(db: Session, family_id: str) -> dict[str, Any]:
    """Build a variation trie from all ECO lines linked to one catalog family."""
    entry = db.get(OpeningsCatalog, family_id)
    if entry is None:
        raise ValueError(f"Catalog family '{family_id}' not found.")

    eco_rows = list(
        db.scalars(
            select(Eco)
            .join(OpeningsCatalogEco, OpeningsCatalogEco.epd == Eco.epd)
            .where(OpeningsCatalogEco.family_id == family_id)
            .order_by(Eco.code.asc(), Eco.name.asc())
        ).all()
    )

    roots: dict[str, _TrieNode] = {}
    total_nodes = 0

    for eco_row in eco_rows:
        sans = parse_pgn_sans(eco_row.pgn)
        if not sans:
            continue

        board = chess.Board()
        current_map = roots
        played_sans: list[str] = []
        last_node: _TrieNode | None = None

        valid = True
        for ply_idx, raw_san in enumerate(sans, start=1):
            try:
                move_obj = board.parse_san(raw_san)
            except ValueError:
                valid = False
                break
            canonical_san = board.san(move_obj)
            uci = move_obj.uci()
            board.push(move_obj)
            played_sans.append(canonical_san)

            node = current_map.get(canonical_san)
            if node is None:
                node = _TrieNode(
                    ply=ply_idx,
                    san=canonical_san,
                    uci=uci,
                    fen=board.fen(),
                    moves=list(played_sans),
                )
                current_map[canonical_san] = node
                total_nodes += 1
            node.line_count += 1
            last_node = node
            current_map = node.children

        if valid and last_node is not None and last_node.eco_code is None:
            last_node.eco_code = eco_row.code
            last_node.eco_name = eco_row.name

    ordered_roots = sorted(roots.values(), key=lambda n: (-n.line_count, n.san))
    return {
        "family_id": entry.family_id,
        "name": entry.name,
        "chooser": entry.chooser,
        "starting_fen": chess.STARTING_FEN,
        "total_nodes": total_nodes,
        "total_lines": len(eco_rows),
        "roots": [node.to_dict() for node in ordered_roots],
    }
