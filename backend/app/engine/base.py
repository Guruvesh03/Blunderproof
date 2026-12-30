"""Stage 1 Evaluator interface, difficulty profiles, and canonical evaluation line model."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import chess


@dataclass(frozen=True, slots=True)
class DifficultyProfile:
    """Engine playing strength settings backed by real UCI options and search limits."""

    id: str
    label: str
    skill_level: int
    limit_strength: bool
    uci_elo: int | None
    depth: int
    time_s: float


DIFFICULTY_PROFILES: dict[str, DifficultyProfile] = {
    "beginner": DifficultyProfile(
        id="beginner",
        label="Beginner (~900)",
        skill_level=1,
        limit_strength=False,
        uci_elo=None,
        depth=4,
        time_s=0.15,
    ),
    "casual": DifficultyProfile(
        id="casual",
        label="Casual (~1350)",
        skill_level=6,
        limit_strength=True,
        uci_elo=1350,
        depth=6,
        time_s=0.25,
    ),
    "club": DifficultyProfile(
        id="club",
        label="Club (~1650)",
        skill_level=12,
        limit_strength=True,
        uci_elo=1650,
        depth=8,
        time_s=0.40,
    ),
    "strong": DifficultyProfile(
        id="strong",
        label="Strong (~2000)",
        skill_level=16,
        limit_strength=True,
        uci_elo=2000,
        depth=10,
        time_s=0.60,
    ),
    "master": DifficultyProfile(
        id="master",
        label="Master (Full)",
        skill_level=20,
        limit_strength=False,
        uci_elo=None,
        depth=14,
        time_s=1.00,
    ),
}


def resolve_difficulty(raw: str | None) -> DifficultyProfile:
    """Return validated difficulty profile defaulting to 'club'."""
    key = (raw or "club").strip().lower()
    if key in DIFFICULTY_PROFILES:
        return DIFFICULTY_PROFILES[key]
    raise ValueError(
        f"Unknown difficulty '{raw}'. Valid options: {', '.join(DIFFICULTY_PROFILES.keys())}"
    )


@dataclass(slots=True)
class EnginePlayResult:
    """Result from engine move generation at a configured difficulty."""

    move_uci: str
    difficulty: str
    depth: int
    skill_level: int
    uci_elo: int | None


@dataclass(slots=True)
class EvalLine:
    """Single principal variation line from White's perspective."""

    move_uci: str
    cp: int | None
    mate: int | None
    pv: list[str]

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dictionary."""
        return {
            "move_uci": self.move_uci,
            "cp": self.cp,
            "mate": self.mate,
            "pv": self.pv,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EvalLine":
        """Deserialize from cached JSON dictionary."""
        return cls(
            move_uci=str(data.get("move_uci") or ""),
            cp=data.get("cp"),
            mate=data.get("mate"),
            pv=[str(m) for m in (data.get("pv") or [])],
        )


class Evaluator(ABC):
    """Abstract Stage 1 position evaluator (native Stockfish now, WASM later)."""

    @abstractmethod
    def evaluate(
        self,
        fen: str,
        depth: int = 14,
        multipv: int = 3,
    ) -> list[EvalLine]:
        """Evaluate a position at the given depth and return up to multipv lines."""

    def play_move(self, fen: str, difficulty: str = "club") -> EnginePlayResult:
        """Select a legal engine move using configured strength profile (fallback uses evaluate)."""
        profile = resolve_difficulty(difficulty)
        board = chess.Board(fen)
        if board.is_game_over(claim_draw=False):
            raise ValueError("Cannot play engine move on a finished position.")
        lines = self.evaluate(fen, depth=profile.depth, multipv=1)
        move_uci = lines[0].move_uci if lines and lines[0].move_uci else ""
        if not move_uci:
            first_legal = next(iter(board.legal_moves), None)
            if first_legal is None:
                raise ValueError("No legal moves available.")
            move_uci = first_legal.uci()
        return EnginePlayResult(
            move_uci=move_uci,
            difficulty=profile.id,
            depth=profile.depth,
            skill_level=profile.skill_level,
            uci_elo=profile.uci_elo,
        )

    def close(self) -> None:  # noqa: B027
        """Release any underlying engine resources."""
