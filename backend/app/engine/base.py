"""Stage 1 Evaluator interface and canonical evaluation line model."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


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

    def close(self) -> None:
        """Release any underlying engine resources."""
