"""Fit scoring and four-slot suggested repertoire for the Openings Catalog."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
import tomllib
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.analysis.patterns import extract_opening_family
from app.core.config import PROJECT_ROOT, Settings
from app.core.settings_store import RuntimeSettings, rating_band_from_label, read_runtime_settings
from app.db.models import Game, OpeningsCatalog, OpeningsCatalogEco
from app.openings.courses import load_all_courses, map_courses_by_family_id
from app.openings.eco import fen_to_epd

_STYLE_INDEX = {"solid": 0, "balanced": 1, "sharp": 2}
_THEORY_INDEX = {"low": 0, "medium": 1, "high": 2}


def default_scoring_config_path() -> Path:
    return PROJECT_ROOT / "backend" / "config" / "openings_scoring.toml"


def load_scoring_config(path: Path | None = None) -> dict[str, Any]:
    """Load scoring weights and thresholds from TOML config."""
    target = path or default_scoring_config_path()
    with target.open("rb") as fh:
        return tomllib.load(fh)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


@dataclass(slots=True)
class FamilyGameStats:
    """Aggregated statistics for one catalog family across stored user games."""

    total_games: int = 0
    played_games: int = 0
    faced_games: int = 0
    wins: int = 0
    draws: int = 0
    losses: int = 0
    analyzed_games: int = 0
    my_moves: int = 0
    my_errors: int = 0

    @property
    def score_fraction(self) -> float:
        if self.total_games <= 0:
            return 0.5
        return (self.wins + 0.5 * self.draws) / self.total_games

    @property
    def score_pct(self) -> float:
        if self.total_games <= 0:
            return 0.0
        return round(self.score_fraction * 100.0, 1)

    @property
    def error_rate_pct(self) -> float | None:
        if self.analyzed_games <= 0 or self.my_moves <= 0:
            return None
        return round((self.my_errors / self.my_moves) * 100.0, 1)


@dataclass(slots=True)
class FitScoreResult:
    """Computed fit score breakdown, reason sentence, and optional role label."""

    score: float
    relevance: float
    struggle: float
    practicality: float
    preference: float
    reason: str
    role_label: str | None
    stats: FamilyGameStats


def _attribute_games_to_families(
    db: Session,
    catalog_rows: list[OpeningsCatalog],
) -> tuple[dict[str, FamilyGameStats], dict[str, list[Game]]]:
    """Match stored games to catalog family_id by longest ECO link, with family-name fallback."""
    epd_to_family: dict[str, str] = {
        row.epd: row.family_id
        for row in db.scalars(select(OpeningsCatalogEco)).all()
    }
    name_to_family: dict[str, str] = {row.name.lower(): row.family_id for row in catalog_rows}
    chooser_by_family: dict[str, str] = {row.family_id: row.chooser for row in catalog_rows}

    games = list(
        db.scalars(
            select(Game)
            .options(selectinload(Game.moves))
            .where(Game.my_color.in_(["white", "black"]))
            .order_by(Game.played_at.desc().nulls_last(), Game.id.desc())
        ).all()
    )

    stats_by_family: dict[str, FamilyGameStats] = defaultdict(FamilyGameStats)
    games_by_family: dict[str, list[Game]] = defaultdict(list)

    for game in games:
        family_id: str | None = None
        sorted_moves = sorted(game.moves, key=lambda m: m.ply)
        if sorted_moves and epd_to_family:
            for mv in sorted_moves:
                epd = fen_to_epd(mv.fen_after)
                if epd in epd_to_family:
                    family_id = epd_to_family[epd]

        if family_id is None and game.opening_name:
            fam_label = extract_opening_family(game.opening_name, game.eco).lower()
            family_id = name_to_family.get(fam_label)

        if family_id is None:
            continue

        chooser = chooser_by_family.get(family_id)
        if chooser is None:
            continue

        st = stats_by_family[family_id]
        st.total_games += 1
        if game.my_color == chooser:
            st.played_games += 1
        else:
            st.faced_games += 1

        if game.result == "win":
            st.wins += 1
        elif game.result == "draw":
            st.draws += 1
        elif game.result == "loss":
            st.losses += 1

        if game.analysis_status == "done":
            st.analyzed_games += 1
            for mv in sorted_moves:
                if mv.color == game.my_color and not mv.is_book:
                    st.my_moves += 1
                    if mv.classification in ("inaccuracy", "mistake", "blunder"):
                        st.my_errors += 1

        games_by_family[family_id].append(game)

    return stats_by_family, games_by_family


def compute_family_fit(
    entry: OpeningsCatalog,
    stats: FamilyGameStats,
    *,
    rating_band: str,
    preferred_style: str,
    theory_tolerance: str,
    cfg: dict[str, Any],
) -> FitScoreResult:
    """Compute the 0-100 fit score, component breakdown, factual reason, and role label."""
    weights = cfg["weights"]
    thresholds = cfg["thresholds"]
    prac_cfg = cfg["practicality"]
    pref_cfg = cfg["preference"]

    # 1. Relevance (0..40)
    full_games = max(1, int(thresholds.get("relevance_full_games", 10)))
    relevance = float(weights["relevance"]) * min(1.0, stats.total_games / full_games)

    # 2. Struggle (0..20)
    min_struggle_games = int(thresholds.get("struggle_min_games", 5))
    struggle = 0.0
    if stats.total_games >= min_struggle_games:
        baseline = float(thresholds.get("struggle_score_baseline", 0.5))
        span = max(0.01, float(thresholds.get("struggle_score_span", 0.3)))
        score_comp = _clamp((baseline - stats.score_fraction) / span, 0.0, 1.0)
        if stats.analyzed_games >= min_struggle_games and stats.my_moves > 0:
            err_rate = stats.my_errors / stats.my_moves
            err_cap = max(0.01, float(thresholds.get("struggle_error_cap", 0.25)))
            blend = float(thresholds.get("struggle_error_blend", 0.3))
            err_comp = _clamp(err_rate / err_cap, 0.0, 1.0)
            combined = (1.0 - blend) * score_comp + blend * err_comp
        else:
            combined = score_comp
        struggle = float(weights["struggle"]) * combined

    # 3. Practicality (0..25)
    theory_factors = prac_cfg["theory_factors"]
    theory_factor = float(theory_factors.get(entry.theory, 0.6))
    level_factors = prac_cfg["level_factors"]
    level_factor = (
        float(level_factors["advanced_for_beginner"])
        if entry.level == "advanced" and rating_band == "beginner"
        else float(level_factors["default"])
    )
    practicality = float(weights["practicality"]) * theory_factor * level_factor

    # 4. Preference (0..15)
    if preferred_style == "none" or preferred_style not in _STYLE_INDEX:
        style_match = float(pref_cfg["no_preference_style"])
    elif preferred_style == entry.style:
        style_match = float(pref_cfg["exact_style"])
    elif abs(_STYLE_INDEX[preferred_style] - _STYLE_INDEX.get(entry.style, 1)) == 1:
        style_match = float(pref_cfg["adjacent_style"])
    else:
        style_match = float(pref_cfg["opposite_style"])

    steps_above = _THEORY_INDEX.get(entry.theory, 1) - _THEORY_INDEX.get(theory_tolerance, 1)
    if steps_above <= 0:
        theory_match = float(pref_cfg["theory_step_0"])
    elif steps_above == 1:
        theory_match = float(pref_cfg["theory_step_1"])
    else:
        theory_match = float(pref_cfg["theory_step_2"])

    preference = float(weights["preference"]) * style_match * theory_match

    total_score = round(_clamp(relevance + struggle + practicality + preference, 0.0, 100.0), 1)
    relevance = round(relevance, 1)
    struggle = round(struggle, 1)
    practicality = round(practicality, 1)
    preference = round(preference, 1)

    # Role label
    role_label: str | None = None
    keep_min = int(thresholds.get("keep_playing_min_games", 5))
    keep_score = float(thresholds.get("keep_playing_min_score", 0.55))
    learn_min = int(thresholds.get("learn_first_min_games", 5))
    learn_score = float(thresholds.get("learn_first_max_score", 0.5))
    good_fit_min = float(thresholds.get("good_fit_min_practicality_plus_pref", 22.0))

    if stats.faced_games >= learn_min and stats.score_fraction < learn_score:
        role_label = "Learn first"
    elif stats.total_games >= learn_min and stats.score_fraction < learn_score and stats.faced_games >= stats.played_games:
        role_label = "Learn first"
    elif stats.played_games >= keep_min and stats.score_fraction >= keep_score:
        role_label = "Keep playing"
    elif stats.total_games == 0 and (practicality + preference) >= good_fit_min:
        role_label = "Good fit, untried"
    elif entry.theory == "high":
        role_label = "Heavy theory"

    # Build one-sentence reason from the two biggest components using real numbers.
    clauses: list[tuple[float, str]] = [
        (
            relevance,
            f"seen in {stats.total_games} game{'s' if stats.total_games != 1 else ''} ({stats.score_pct:.0f}% score)"
            if stats.total_games > 0
            else "0 games recorded so far",
        ),
        (
            struggle,
            f"{stats.score_pct:.0f}% score across {stats.total_games} games needs repair"
            if stats.total_games >= min_struggle_games
            else "low struggle weight",
        ),
        (
            practicality,
            f"{entry.theory} theory ({entry.line_count} ECO lines) fits {rating_band} level",
        ),
        (
            preference,
            f"{entry.style} style matches {'any preference' if preferred_style == 'none' else preferred_style} within {theory_tolerance} theory tolerance",
        ),
    ]
    top_two = sorted(clauses, key=lambda item: item[0], reverse=True)[:2]
    first_clause = top_two[0][1][0].upper() + top_two[0][1][1:]
    second_clause = top_two[1][1]
    reason = f"{first_clause}, and {second_clause}."

    return FitScoreResult(
        score=total_score,
        relevance=relevance,
        struggle=struggle,
        practicality=practicality,
        preference=preference,
        reason=reason,
        role_label=role_label,
        stats=stats,
    )


def score_all_catalog_entries(
    db: Session,
    env_settings: Settings,
    *,
    runtime: RuntimeSettings | None = None,
    courses_by_family: dict[str, list[Any]] | None = None,
) -> tuple[
    list[tuple[OpeningsCatalog, FitScoreResult, list[str], dict[str, list[Game]]]],
    RuntimeSettings,
    str,
]:
    """Load openings_catalog and score every entry for the active user."""
    runtime_cfg = runtime or read_runtime_settings(db, env_settings)
    rating_band = rating_band_from_label(runtime_cfg.my_rating_label)
    cfg = load_scoring_config()

    catalog_rows = list(
        db.scalars(select(OpeningsCatalog).order_by(OpeningsCatalog.name.asc())).all()
    )
    stats_by_family, games_by_family = _attribute_games_to_families(db, catalog_rows)
    if courses_by_family is None:
        courses = load_all_courses(include_drafts=True)
        courses_by_family = map_courses_by_family_id(courses)

    scored: list[tuple[OpeningsCatalog, FitScoreResult, list[str], dict[str, list[Game]]]] = []
    for entry in catalog_rows:
        fit = compute_family_fit(
            entry,
            stats_by_family.get(entry.family_id, FamilyGameStats()),
            rating_band=rating_band,
            preferred_style=runtime_cfg.preferred_style,
            theory_tolerance=runtime_cfg.theory_tolerance,
            cfg=cfg,
        )
        linked_courses = [
            c.id for c in courses_by_family.get(entry.family_id, []) if c.validated
        ]
        scored.append((entry, fit, linked_courses, games_by_family))

    return scored, runtime_cfg, rating_band


def compute_suggested_repertoire(
    scored_entries: list[tuple[OpeningsCatalog, FitScoreResult, list[str], Any]],
) -> list[dict[str, Any]]:
    """Select main + backup picks across White, Black vs 1.e4, Black vs 1.d4, and Black vs other."""
    slots = [
        (
            "white",
            "White",
            lambda e: e.chooser == "white",
        ),
        (
            "vs_e4",
            "Black vs 1.e4",
            lambda e: e.chooser == "black" and e.first_move_group == "1.e4",
        ),
        (
            "vs_d4",
            "Black vs 1.d4",
            lambda e: e.chooser == "black" and e.first_move_group == "1.d4",
        ),
        (
            "vs_other",
            "Black vs other",
            lambda e: e.chooser == "black" and e.first_move_group in ("1.c4", "1.Nf3", "other"),
        ),
    ]

    def _entry_dict(
        entry: OpeningsCatalog,
        fit: FitScoreResult,
        linked_course_ids: list[str],
    ) -> dict[str, Any]:
        codes = json.loads(entry.eco_codes_json or "[]")
        return {
            "family_id": entry.family_id,
            "name": entry.name,
            "eco_codes": codes,
            "eco_range": entry.eco_range,
            "entry_pgn": entry.entry_pgn,
            "line_count": entry.line_count,
            "first_move_group": entry.first_move_group,
            "chooser": entry.chooser,
            "theory": entry.theory,
            "style": entry.style,
            "level": entry.level,
            "tags_source": entry.tags_source,
            "rare": entry.rare,
            "has_gambit": entry.has_gambit,
            "primer_status": entry.primer_status,
            "course_status": "full_course"
            if linked_course_ids
            else ("primer" if entry.primer_status in ("draft", "reviewed") else "line_only"),
            "course_ids": linked_course_ids,
            "fit_score": fit.score,
            "relevance": fit.relevance,
            "struggle": fit.struggle,
            "practicality": fit.practicality,
            "preference": fit.preference,
            "reason": fit.reason,
            "role_label": fit.role_label,
            "games_in_family": fit.stats.total_games,
            "played_games": fit.stats.played_games,
            "faced_games": fit.stats.faced_games,
            "score_pct": fit.stats.score_pct,
            "error_rate_pct": fit.stats.error_rate_pct,
        }

    result: list[dict[str, Any]] = []
    for slot_id, label, pred in slots:
        candidates = [
            item for item in scored_entries if pred(item[0])
        ]
        candidates.sort(
            key=lambda item: (
                item[1].score,
                not item[0].rare,
                item[1].stats.total_games,
                item[1].practicality,
                item[0].line_count,
            ),
            reverse=True,
        )
        main_pick = (
            _entry_dict(candidates[0][0], candidates[0][1], candidates[0][2])
            if len(candidates) >= 1
            else None
        )
        backup_pick = (
            _entry_dict(candidates[1][0], candidates[1][1], candidates[1][2])
            if len(candidates) >= 2
            else None
        )
        result.append(
            {
                "slot": slot_id,
                "label": label,
                "main": main_pick,
                "backup": backup_pick,
            }
        )
    return result
