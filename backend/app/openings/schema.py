"""Pydantic schema and legality validator for Opening Academy course JSON files."""

from typing import Literal

import chess
from pydantic import BaseModel, Field, model_validator


class OpeningStructure(BaseModel):
    """Typical pawn structure and plan within an opening."""

    name: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)


class LineNote(BaseModel):
    """Move-indexed annotation (1-based ply within the line)."""

    ply: int = Field(..., ge=1)
    text: str = Field(..., min_length=1)


class TrapSpec(BaseModel):
    """Metadata describing bait, sucker blunder, and tactical refutation."""

    bait_ply: int = Field(..., ge=1)
    sucker_ply: int = Field(..., ge=2)
    refutation_moves: list[str] = Field(..., min_length=1)
    strength: Literal["forced", "practical"] | None = None

    @model_validator(mode="after")
    def _check_ply_order(self) -> "TrapSpec":
        if self.sucker_ply <= self.bait_ply:
            raise ValueError("trap.sucker_ply must be strictly greater than trap.bait_ply")
        return self


class OpeningLine(BaseModel):
    """A single main line, variation, deviation, or trap inside a course."""

    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    kind: Literal["main", "variation", "deviation", "trap"]
    moves: list[str] = Field(..., min_length=1)
    notes: list[LineNote] = Field(default_factory=list)
    side_to_benefit: Literal["white", "black"] | None = None
    trap: TrapSpec | None = None

    @model_validator(mode="after")
    def _check_notes_and_trap(self) -> "OpeningLine":
        max_ply = len(self.moves)
        for note in self.notes:
            if note.ply > max_ply:
                raise ValueError(
                    f"Line '{self.id}' note ply {note.ply} exceeds move count {max_ply}"
                )
        if self.trap is not None and self.trap.sucker_ply > max_ply:
            raise ValueError(
                f"Line '{self.id}' trap.sucker_ply {self.trap.sucker_ply} exceeds move count {max_ply}"
            )
        return self


class ValidationReport(BaseModel):
    """Structured legality and structure validation report."""

    valid: bool
    checked_lines: int
    errors: list[str] = Field(default_factory=list)
    checked_at: str | None = None


class OpeningCourse(BaseModel):
    """Complete schema for files stored in data/openings/*.json."""

    id: str = Field(..., min_length=1)
    family_id: str | None = None
    title: str = Field(..., min_length=1)
    side: Literal["white", "black"]
    eco: list[str] = Field(default_factory=list)
    summary: str = Field(..., min_length=1)
    ideas: list[str] = Field(default_factory=list)
    plans: list[str] = Field(default_factory=list)
    structures: list[OpeningStructure] = Field(default_factory=list)
    mistakes_to_avoid: list[str] = Field(default_factory=list)
    lines: list[OpeningLine] = Field(..., min_length=1)
    reviewed: bool = False
    validated: bool = False
    validation_report: ValidationReport | None = None


def validate_course_legality(course: OpeningCourse) -> list[str]:
    """Verify every move and trap refutation in a course is legal via python-chess."""
    errors: list[str] = []
    seen_line_ids: set[str] = set()

    for line in course.lines:
        if line.id in seen_line_ids:
            errors.append(f"Duplicate line id '{line.id}' in course '{course.id}'.")
        seen_line_ids.add(line.id)

        board = chess.Board()
        sucker_board: chess.Board | None = None

        for idx, san in enumerate(line.moves, start=1):
            try:
                board.push_san(san)
            except ValueError as exc:
                errors.append(
                    f"Course '{course.id}' line '{line.id}' illegal move at ply {idx} ('{san}'): {exc}"
                )
                break
            if line.trap is not None and idx == line.trap.sucker_ply:
                sucker_board = board.copy()

        if line.trap is not None:
            if sucker_board is None:
                errors.append(
                    f"Course '{course.id}' line '{line.id}' could not reach sucker_ply {line.trap.sucker_ply}."
                )
            else:
                ref_board = sucker_board.copy()
                for r_idx, ref_san in enumerate(line.trap.refutation_moves, start=1):
                    try:
                        ref_board.push_san(ref_san)
                    except ValueError as exc:
                        errors.append(
                            f"Course '{course.id}' line '{line.id}' illegal refutation move #{r_idx} ('{ref_san}'): {exc}"
                        )
                        break

    return errors


def export_course_json_schema() -> dict:
    """Return JSON Schema for OpeningCourse files."""
    return OpeningCourse.model_json_schema()
