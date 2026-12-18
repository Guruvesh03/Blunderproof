"""Openings catalog, variation explorer, lazy primers, Academy courses, and spaced-repetition endpoints."""

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_db
from app.api.schemas import (
    CatalogDetailOut,
    CatalogEntryOut,
    CatalogFamilyStatsOut,
    CatalogGameSummaryOut,
    CatalogListResponse,
    CatalogPrimerOut,
    CatalogTreeNodeOut,
    CatalogTreeOut,
    OpeningCourseOut,
    OpeningCourseSummaryOut,
    OpeningPreferencesOut,
    OpeningPreferencesUpdate,
    OpeningProgressItemOut,
    OpeningProgressRequest,
    OpeningProgressUpdateOut,
    PrimerTrapOut,
    RepertoireSlotOut,
    SuggestedRepertoireOut,
)
from app.core.config import Settings
from app.core.settings_store import (
    rating_band_from_label,
    read_runtime_settings,
    update_runtime_settings,
)
from app.db.models import Eco, OpeningsCatalogEco
from app.openings.catalog import normalize_opening_key
from app.openings.courses import (
    CourseNotFoundError,
    get_course_by_id,
    list_opening_progress,
    load_all_courses,
    map_courses_by_family_id,
    record_opening_progress,
)
from app.openings.fit import (
    compute_suggested_repertoire,
    score_all_catalog_entries,
)
from app.openings.primer import generate_or_get_primer, parse_stored_primer
from app.openings.tree import build_family_tree

router = APIRouter(prefix="/openings", tags=["openings"])

_TRAP_KEYWORDS = (
    "trap",
    "fried liver",
    "englund",
    "halosar",
    "blackburne",
    "budapest",
    "elephant",
    "siberian",
    "lasker",
    "stafford",
    "schliemann",
)


def _families_with_traps(
    db: Session,
    courses_by_family: dict[str, list[Any]],
) -> set[str]:
    trap_families: set[str] = set()
    for fam_id, course_list in courses_by_family.items():
        if any(
            ln.kind == "trap" or ln.trap is not None
            for c in course_list
            if c.validated
            for ln in c.lines
        ):
            trap_families.add(fam_id)

    rows = db.execute(
        select(OpeningsCatalogEco.family_id, Eco.name).join(
            Eco, Eco.epd == OpeningsCatalogEco.epd
        )
    ).all()
    for fam_id, eco_name in rows:
        low = (eco_name or "").lower()
        if any(kw in low for kw in _TRAP_KEYWORDS):
            trap_families.add(fam_id)
    return trap_families


def _build_catalog_entry_out(
    entry,
    fit,
    course_ids: list[str],
    trap_families: set[str],
) -> CatalogEntryOut:
    primer_data = parse_stored_primer(entry)
    primer_has_traps = bool(primer_data and primer_data.get("traps"))
    codes = json.loads(entry.eco_codes_json or "[]")
    course_status = (
        "full_course"
        if course_ids
        else ("primer" if entry.primer_status in ("draft", "reviewed") else "line_only")
    )
    return CatalogEntryOut(
        family_id=entry.family_id,
        name=entry.name,
        eco_codes=codes,
        eco_range=entry.eco_range,
        entry_pgn=entry.entry_pgn,
        line_count=entry.line_count,
        first_move_group=entry.first_move_group,
        chooser=entry.chooser,
        theory=entry.theory,
        style=entry.style,
        level=entry.level,
        tags_source=entry.tags_source,
        rare=entry.rare,
        has_gambit=entry.has_gambit,
        has_traps=(entry.family_id in trap_families) or primer_has_traps,
        primer_status=entry.primer_status,
        course_status=course_status,
        course_ids=course_ids,
        fit_score=fit.score,
        relevance=fit.relevance,
        struggle=fit.struggle,
        practicality=fit.practicality,
        preference=fit.preference,
        reason=fit.reason,
        role_label=fit.role_label,
        games_in_family=fit.stats.total_games,
        played_games=fit.stats.played_games,
        faced_games=fit.stats.faced_games,
        score_pct=fit.stats.score_pct,
        error_rate_pct=fit.stats.error_rate_pct,
    )


@router.get("/preferences", response_model=OpeningPreferencesOut)
def get_opening_preferences(
    db: Session = Depends(get_db),
    env_settings: Settings = Depends(get_app_settings),
) -> OpeningPreferencesOut:
    """Return Preferred style, Theory tolerance, and derived rating band."""
    current = read_runtime_settings(db, env_settings)
    return OpeningPreferencesOut(
        preferred_style=current.preferred_style,
        theory_tolerance=current.theory_tolerance,
        rating_band=rating_band_from_label(current.my_rating_label),
    )


@router.put("/preferences", response_model=OpeningPreferencesOut)
def put_opening_preferences(
    payload: OpeningPreferencesUpdate,
    db: Session = Depends(get_db),
    env_settings: Settings = Depends(get_app_settings),
) -> OpeningPreferencesOut:
    """Update Preferred style and Theory tolerance preferences."""
    updated = update_runtime_settings(
        db,
        env_settings,
        preferred_style=payload.preferred_style,
        theory_tolerance=payload.theory_tolerance,
    )
    return OpeningPreferencesOut(
        preferred_style=updated.preferred_style,
        theory_tolerance=updated.theory_tolerance,
        rating_band=rating_band_from_label(updated.my_rating_label),
    )


@router.get("/catalog", response_model=CatalogListResponse)
def get_openings_catalog(
    tab: str = Query(default="for_you"),
    q: str = Query(default=""),
    theory: str | None = Query(default=None),
    style: str | None = Query(default=None),
    level: str | None = Query(default=None),
    in_games: bool | None = Query(default=None),
    has_course: bool | None = Query(default=None),
    sort: str = Query(default="fit"),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    env_settings: Settings = Depends(get_app_settings),
) -> CatalogListResponse:
    """List ECO opening families ranked by fit score with tabs, search, and filters."""
    courses_by_family = map_courses_by_family_id(load_all_courses(include_drafts=False))
    scored, runtime_cfg, rating_band = score_all_catalog_entries(
        db, env_settings, courses_by_family=courses_by_family
    )
    trap_families = _families_with_traps(db, courses_by_family)

    entries = [
        _build_catalog_entry_out(entry, fit, course_ids, trap_families)
        for entry, fit, course_ids, _ in scored
    ]

    tab_norm = tab.strip().lower()
    if tab_norm == "white":
        entries = [e for e in entries if e.chooser == "white"]
    elif tab_norm == "vs_e4":
        entries = [
            e for e in entries if e.chooser == "black" and e.first_move_group == "1.e4"
        ]
    elif tab_norm == "vs_d4":
        entries = [
            e for e in entries if e.chooser == "black" and e.first_move_group == "1.d4"
        ]
    elif tab_norm == "other":
        entries = [
            e
            for e in entries
            if e.first_move_group in ("1.c4", "1.Nf3", "other")
        ]
    elif tab_norm == "gambits":
        entries = [e for e in entries if e.has_gambit]
    elif tab_norm == "traps":
        entries = [e for e in entries if e.has_traps]

    query_norm = normalize_opening_key(q)
    if query_norm:
        entries = [
            e
            for e in entries
            if query_norm in normalize_opening_key(e.name)
            or query_norm in e.eco_range.lower()
            or query_norm in e.entry_pgn.lower()
            or any(query_norm in c.lower() for c in e.eco_codes)
        ]

    if theory:
        t_norm = theory.strip().lower()
        entries = [e for e in entries if e.theory == t_norm]
    if style:
        s_norm = style.strip().lower()
        entries = [e for e in entries if e.style == s_norm]
    if level:
        l_norm = level.strip().lower()
        entries = [e for e in entries if e.level == l_norm]
    if in_games is True:
        entries = [e for e in entries if e.games_in_family > 0]
    elif in_games is False:
        entries = [e for e in entries if e.games_in_family == 0]
    if has_course is True:
        entries = [e for e in entries if len(e.course_ids) > 0]
    elif has_course is False:
        entries = [e for e in entries if len(e.course_ids) == 0]

    sort_norm = sort.strip().lower()
    if sort_norm == "alpha":
        entries.sort(key=lambda e: normalize_opening_key(e.name))
    elif sort_norm == "eco":
        entries.sort(key=lambda e: (e.eco_range, normalize_opening_key(e.name)))
    elif sort_norm == "games":
        entries.sort(
            key=lambda e: (-e.games_in_family, -e.fit_score, normalize_opening_key(e.name))
        )
    else:
        entries.sort(
            key=lambda e: (
                -e.fit_score,
                -e.games_in_family,
                -e.line_count,
                normalize_opening_key(e.name),
            )
        )

    total = len(entries)
    paged = entries[offset : offset + limit]
    return CatalogListResponse(
        items=paged,
        total=total,
        rating_band=rating_band,
        preferred_style=runtime_cfg.preferred_style,
        theory_tolerance=runtime_cfg.theory_tolerance,
    )


@router.get("/suggestion", response_model=SuggestedRepertoireOut)
def get_openings_suggestion(
    db: Session = Depends(get_db),
    env_settings: Settings = Depends(get_app_settings),
) -> SuggestedRepertoireOut:
    """Return suggested main + backup openings across the four repertoire slots."""
    courses_by_family = map_courses_by_family_id(load_all_courses(include_drafts=False))
    scored, runtime_cfg, rating_band = score_all_catalog_entries(
        db, env_settings, courses_by_family=courses_by_family
    )
    trap_families = _families_with_traps(db, courses_by_family)
    raw_slots = compute_suggested_repertoire(scored)

    slots_out: list[RepertoireSlotOut] = []
    for slot in raw_slots:
        main_dict = slot["main"]
        backup_dict = slot["backup"]
        if main_dict is not None:
            main_dict["has_traps"] = main_dict["family_id"] in trap_families
        if backup_dict is not None:
            backup_dict["has_traps"] = backup_dict["family_id"] in trap_families
        slots_out.append(
            RepertoireSlotOut(
                slot=slot["slot"],
                label=slot["label"],
                main=CatalogEntryOut(**main_dict) if main_dict else None,
                backup=CatalogEntryOut(**backup_dict) if backup_dict else None,
            )
        )

    return SuggestedRepertoireOut(
        rating_band=rating_band,
        preferred_style=runtime_cfg.preferred_style,
        theory_tolerance=runtime_cfg.theory_tolerance,
        slots=slots_out,
    )


@router.get("/catalog/{family_id}", response_model=CatalogDetailOut)
def get_catalog_family_detail(
    family_id: str,
    db: Session = Depends(get_db),
    env_settings: Settings = Depends(get_app_settings),
) -> CatalogDetailOut:
    """Return detailed fit breakdown, primer, linked courses, and personal games for one family."""
    courses_by_family = map_courses_by_family_id(load_all_courses(include_drafts=False))
    scored, _, _ = score_all_catalog_entries(
        db, env_settings, courses_by_family=courses_by_family
    )
    trap_families = _families_with_traps(db, courses_by_family)

    match = next((item for item in scored if item[0].family_id == family_id), None)
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Opening catalog family '{family_id}' not found.",
        )

    entry, fit, course_ids, games_by_family = match
    entry_out = _build_catalog_entry_out(entry, fit, course_ids, trap_families)
    linked_courses = [
        OpeningCourseOut.model_validate(c.model_dump())
        for c in courses_by_family.get(family_id, [])
        if c.validated
    ]

    raw_primer = parse_stored_primer(entry)
    primer_out = CatalogPrimerOut(
        status="ok" if raw_primer is not None else "none",
        primer_status=entry.primer_status,
        reviewed=entry.primer_status == "reviewed",
        cached=raw_primer is not None,
        provider=entry.primer_provider,
        model=entry.primer_model,
        ideas=list(raw_primer.get("ideas", [])) if raw_primer else [],
        plans=list(raw_primer.get("plans", [])) if raw_primer else [],
        structures=list(raw_primer.get("structures", [])) if raw_primer else [],
        mistakes=list(raw_primer.get("mistakes", [])) if raw_primer else [],
        traps=[
            PrimerTrapOut(**t) for t in (raw_primer.get("traps", []) if raw_primer else [])
        ],
    )

    fam_games = games_by_family.get(family_id, [])
    game_rows = [
        CatalogGameSummaryOut(
            id=g.id,
            played_at=g.played_at,
            my_color=g.my_color,
            opponent_username=g.opponent_username,
            result=g.result,
            accuracy_me=g.accuracy_me,
            opening_name=g.opening_name,
            analysis_status=g.analysis_status,
        )
        for g in fam_games
    ]

    stats_out = CatalogFamilyStatsOut(
        total_games=fit.stats.total_games,
        played_games=fit.stats.played_games,
        faced_games=fit.stats.faced_games,
        wins=fit.stats.wins,
        draws=fit.stats.draws,
        losses=fit.stats.losses,
        score_pct=fit.stats.score_pct,
        analyzed_games=fit.stats.analyzed_games,
        error_rate_pct=fit.stats.error_rate_pct,
    )

    return CatalogDetailOut(
        entry=entry_out,
        stats=stats_out,
        games=game_rows,
        courses=linked_courses,
        primer=primer_out,
    )


@router.get("/catalog/{family_id}/tree", response_model=CatalogTreeOut)
def get_catalog_family_tree(
    family_id: str,
    db: Session = Depends(get_db),
) -> CatalogTreeOut:
    """Return the ECO variation prefix trie for an opening catalog family."""
    try:
        tree_data = build_family_tree(db, family_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return CatalogTreeOut(
        family_id=tree_data["family_id"],
        name=tree_data["name"],
        chooser=tree_data["chooser"],
        starting_fen=tree_data["starting_fen"],
        total_nodes=tree_data["total_nodes"],
        total_lines=tree_data["total_lines"],
        roots=[CatalogTreeNodeOut.model_validate(r) for r in tree_data["roots"]],
    )


@router.post("/catalog/{family_id}/primer", response_model=CatalogPrimerOut)
def post_catalog_family_primer(
    family_id: str,
    force: bool = Query(default=False),
    db: Session = Depends(get_db),
    env_settings: Settings = Depends(get_app_settings),
) -> CatalogPrimerOut:
    """Lazily generate (and cache) an AI-drafted primer for an opening catalog family."""
    try:
        res = generate_or_get_primer(db, family_id, force=force, settings=env_settings)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    primer = res.primer or {}
    return CatalogPrimerOut(
        status=res.status,
        primer_status=res.primer_status,
        reviewed=res.reviewed,
        cached=res.cached,
        message=res.message,
        provider=res.provider,
        model=res.model,
        ideas=list(primer.get("ideas", [])),
        plans=list(primer.get("plans", [])),
        structures=list(primer.get("structures", [])),
        mistakes=list(primer.get("mistakes", [])),
        traps=[PrimerTrapOut(**t) for t in primer.get("traps", [])],
    )


@router.get("/courses", response_model=list[OpeningCourseSummaryOut])
def get_opening_courses(
    drafts: bool = Query(default=False),
) -> list[OpeningCourseSummaryOut]:
    """List Academy courses (unvalidated courses hidden unless ?drafts=1)."""
    courses = load_all_courses(include_drafts=drafts)
    return [
        OpeningCourseSummaryOut(
            id=c.id,
            family_id=c.family_id,
            title=c.title,
            side=c.side,
            eco=c.eco,
            summary=c.summary,
            line_count=len(c.lines),
            trap_count=sum(1 for ln in c.lines if ln.kind == "trap"),
            reviewed=c.reviewed,
            validated=c.validated,
        )
        for c in courses
    ]


@router.get("/courses/{course_id}", response_model=OpeningCourseOut)
def get_opening_course_detail(course_id: str) -> OpeningCourseOut:
    """Return full lines, notes, ideas, and traps for one Academy course."""
    try:
        course = get_course_by_id(course_id)
    except CourseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return OpeningCourseOut.model_validate(course.model_dump())


@router.get("/progress", response_model=list[OpeningProgressItemOut])
def get_opening_progress_list(
    db: Session = Depends(get_db),
) -> list[OpeningProgressItemOut]:
    """Return Leitner spaced-repetition state per opening line."""
    return [OpeningProgressItemOut(**item) for item in list_opening_progress(db)]


@router.post("/progress", response_model=OpeningProgressUpdateOut)
def post_opening_progress(
    payload: OpeningProgressRequest,
    db: Session = Depends(get_db),
) -> OpeningProgressUpdateOut:
    """Record a drill recall result for an opening line and reschedule it."""
    data = record_opening_progress(db, line_id=payload.line_id, correct=payload.correct)
    return OpeningProgressUpdateOut(**data)
