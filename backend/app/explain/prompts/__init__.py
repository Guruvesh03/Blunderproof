"""Versioned prompt templates for coach move explanations, game summaries, and Q&A."""

import json
from typing import Any

PROMPT_VERSION = "v1"


def build_coach_system_prompt(rating_label: str) -> str:
    """Return the system prompt tailored to the user's rating label."""
    level = rating_label.strip() or "club blitz"
    return (
        f"You are a direct, concrete chess coach reviewing blitz games for a {level} player. "
        "Be concise, practical, and objective. No fluff, no moralizing, no exclamation marks. "
        "You only receive structured engine facts and legal move lines; never invent moves, "
        "squares, or variations that are not legal in the position or present in the supplied best line. "
        "Always respond with strict JSON only."
    )


def build_single_move_prompt(payload: dict[str, Any], *, deep: bool = False) -> str:
    """Build user prompt for a single move explanation."""
    depth_instruction = (
        "Provide a deeper concrete explanation comparing the played move against the engine's "
        "principal variation and explaining the tactical or positional refutation."
        if deep
        else "Explain the mistake concisely in 1-2 sentences, give one concrete takeaway lesson, and name the pattern."
    )
    schema = '{"explanation": string, "lesson": string, "pattern": string}'
    return (
        f"{depth_instruction}\n"
        f"Return strict JSON matching {schema}.\n"
        f"Move facts:\n{json.dumps(payload, indent=2)}"
    )


def build_batch_moves_prompt(items: list[dict[str, Any]]) -> str:
    """Build user prompt for up to 6 moves batched in one LLM request."""
    schema = (
        '{"moves": [{"ply": integer, "explanation": string, "lesson": string, "pattern": string}]}'
    )
    return (
        "For each move below, write a concise 1-2 sentence explanation grounded strictly in the "
        "supplied facts, one actionable lesson, and a short pattern label.\n"
        f"Return strict JSON matching {schema}.\n"
        f"Moves:\n{json.dumps(items, indent=2)}"
    )


def build_game_summary_prompt(summary_payload: dict[str, Any]) -> str:
    """Build user prompt for a single whole-game summary."""
    schema = (
        '{"strengths": [string], "recurring_problems": [string, string, string], "practice_focus": string}'
    )
    return (
        "Summarize this game for the player: list concrete strengths (1-2 items), "
        "up to 3 recurring problems shown in the errors, and one specific thing to practice next.\n"
        f"Return strict JSON matching {schema}.\n"
        f"Game facts:\n{json.dumps(summary_payload, indent=2)}"
    )


def build_ask_prompt(facts_payload: dict[str, Any], question: str) -> str:
    """Build user prompt for an interactive question about a board position."""
    schema = '{"answer": string}'
    return (
        "Answer the player's question using only the structured position and engine facts below. "
        "Only mention moves that are legal in this position or appear in the engine lines. "
        "Keep the answer concise and concrete.\n"
        f"Return strict JSON matching {schema}.\n"
        f"Question: {question.strip()}\n"
        f"Position facts:\n{json.dumps(facts_payload, indent=2)}"
    )
