"""Openings repertoire statistics computed from all stored games (no engine needed)."""

from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.analysis.patterns import extract_opening_family
from app.db.models import Eco, Game, Move, OpeningsCatalog
from app.openings.courses import load_all_courses, match_course_for_opening
from app.openings.eco import detect_opening_and_book


def _eval_to_my_cp(move: Move, my_color: str) -> float | None:
    """Convert a move's post-ply White eval/mate into my-perspective centipawns."""
    white_cp: float | None = None
    if move.mate_after is not None:
        if move.mate_after == 0:
            # Terminal checkmate: whoever moved at this ply delivered mate.
            white_cp = 1000.0 if move.color == "white" else -1000.0
        else:
            white_cp = 1000.0 if move.mate_after > 0 else -1000.0
    elif move.eval_after_cp is not None:
        white_cp = float(move.eval_after_cp)

    if white_cp is None:
        return None
    return white_cp if my_color == "white" else -white_cp


def _format_move_label(ply: int, san: str) -> str:
    move_num = (ply + 1) // 2
    sep = "." if ply % 2 == 1 else "..."
    return f"{move_num}{sep}{san}"


def compute_openings_report(
    db: Session,
    *,
    courses_dir: Path | None = None,
) -> dict[str, Any]:
    """Aggregate stored games by my color and opening family (no engine required)."""
    games = list(
        db.scalars(
            select(Game)
            .options(selectinload(Game.moves))
            .where(Game.my_color.in_(["white", "black"]))
            .order_by(Game.played_at.desc().nulls_last(), Game.id.desc())
        ).all()
    )

    eco_has_rows = db.scalar(select(Eco.epd).limit(1)) is not None
    courses = load_all_courses(courses_dir=courses_dir, include_drafts=False)
    catalog_name_to_family = {
        row.name.lower(): row.family_id
        for row in db.scalars(select(OpeningsCatalog)).all()
    }

    grouped: dict[tuple[str, str], dict[str, Any]] = {}

    for game in games:
        my_color = game.my_color or "white"
        sorted_moves = sorted(game.moves, key=lambda m: m.ply)

        eco_code = game.eco
        opening_name = game.opening_name
        book_flags = [bool(m.is_book) for m in sorted_moves]

        # If stored game has no book flags yet and ECO table is populated, detect on the fly cleanly.
        if sorted_moves and eco_has_rows and not any(book_flags):
            det_eco, det_name, det_flags = detect_opening_and_book(db, sorted_moves)
            if not eco_code and det_eco:
                eco_code = det_eco
            if not opening_name and det_name:
                opening_name = det_name
            book_flags = det_flags

        family = extract_opening_family(opening_name, eco_code)
        key = (my_color, family)

        bucket = grouped.setdefault(
            key,
            {
                "side": my_color,
                "family": family,
                "eco": eco_code,
                "games": 0,
                "wins": 0,
                "draws": 0,
                "losses": 0,
                "analyzed_games": 0,
                "accuracies": [],
                "eval_ply20_cps": [],
                "leave_book_events": Counter(),
                "opp_replies_by_ply": defaultdict(Counter),
            },
        )
        if not bucket["eco"] and eco_code:
            bucket["eco"] = eco_code

        bucket["games"] += 1
        if game.result == "win":
            bucket["wins"] += 1
        elif game.result == "draw":
            bucket["draws"] += 1
        elif game.result == "loss":
            bucket["losses"] += 1

        if game.analysis_status == "done":
            bucket["analyzed_games"] += 1
            if game.accuracy_me is not None:
                bucket["accuracies"].append(float(game.accuracy_me))
            ply20 = next((m for m in sorted_moves if m.ply == 20), None)
            if ply20 is not None:
                my_cp = _eval_to_my_cp(ply20, my_color)
                if my_cp is not None:
                    bucket["eval_ply20_cps"].append(my_cp)

        # Find first ply where MY move leaves book (after at least 1 recognized book ply).
        if sorted_moves and any(book_flags):
            for idx, mv in enumerate(sorted_moves):
                if not book_flags[idx] and mv.color == my_color:
                    bucket["leave_book_events"][(mv.ply, mv.san)] += 1
                    break

        # Record opponent's opening replies across plies 1..8.
        for mv in sorted_moves:
            if mv.ply > 8:
                break
            if mv.color != my_color:
                bucket["opp_replies_by_ply"][mv.ply][mv.san] += 1

    rows: list[dict[str, Any]] = []
    for (_, _), b in grouped.items():
        n_games = b["games"]
        score_pct = ((b["wins"] + 0.5 * b["draws"]) / n_games * 100.0) if n_games else 0.0
        avg_acc = (
            round(sum(b["accuracies"]) / len(b["accuracies"]), 1)
            if b["accuracies"]
            else None
        )
        avg_eval20 = (
            round(sum(b["eval_ply20_cps"]) / len(b["eval_ply20_cps"]), 1)
            if b["eval_ply20_cps"]
            else None
        )

        leave_events: Counter = b["leave_book_events"]
        common_leave_book = None
        if leave_events:
            (l_ply, l_san), l_count = leave_events.most_common(1)[0]
            common_leave_book = {
                "ply": l_ply,
                "move_san": l_san,
                "label": _format_move_label(l_ply, l_san),
                "count": l_count,
            }

        # Pick opponent replies from the earliest branching ply (or earliest recorded reply ply).
        opp_replies: list[dict[str, Any]] = []
        replies_map: dict[int, Counter] = b["opp_replies_by_ply"]
        if replies_map:
            sorted_plies = sorted(replies_map.keys())
            branch_ply = next(
                (p for p in sorted_plies if len(replies_map[p]) > 1),
                sorted_plies[-1],
            )
            for san, cnt in replies_map[branch_ply].most_common(3):
                opp_replies.append(
                    {
                        "ply": branch_ply,
                        "san": san,
                        "label": _format_move_label(branch_ply, san),
                        "count": cnt,
                    }
                )

        course_id = match_course_for_opening(
            courses, side=b["side"], family=b["family"], eco=b["eco"]
        )
        matched_family_id = catalog_name_to_family.get(b["family"].lower())
        if matched_family_id is None and course_id:
            matched_course = next((c for c in courses if c.id == course_id), None)
            if matched_course and matched_course.family_id:
                matched_family_id = matched_course.family_id

        rows.append(
            {
                "side": b["side"],
                "family": b["family"],
                "eco": b["eco"],
                "games": n_games,
                "wins": b["wins"],
                "draws": b["draws"],
                "losses": b["losses"],
                "score_pct": round(score_pct, 1),
                "analyzed_games": b["analyzed_games"],
                "avg_accuracy": avg_acc,
                "avg_eval_ply20_cp": avg_eval20,
                "common_leave_book": common_leave_book,
                "opponent_replies": opp_replies,
                "matching_course_id": course_id,
                "matching_family_id": matched_family_id,
            }
        )

    rows.sort(key=lambda r: (0 if r["side"] == "white" else 1, -r["games"], r["family"].lower()))

    white_rows = [r for r in rows if r["side"] == "white"]
    black_rows = [r for r in rows if r["side"] == "black"]

    # Plain-language best & worst summary
    qualified = [r for r in rows if r["games"] >= 2] or rows
    best_row = max(qualified, key=lambda r: (r["score_pct"], r["games"])) if qualified else None
    worst_row = min(qualified, key=lambda r: (r["score_pct"], -r["games"])) if qualified else None

    summary_lines: list[str] = []
    if not rows:
        summary_lines.append("No games with detected player color are stored yet.")
    elif best_row is not None and worst_row is not None and len(qualified) >= 2:
        summary_lines.append(
            f"Best score: {best_row['family']} as {best_row['side']} at "
            f"{best_row['score_pct']:.0f}% across {best_row['games']} games."
        )
        summary_lines.append(
            f"Lowest score: {worst_row['family']} as {worst_row['side']} at "
            f"{worst_row['score_pct']:.0f}% across {worst_row['games']} games."
        )
    elif best_row is not None:
        summary_lines.append(
            f"Most played opening: {best_row['family']} as {best_row['side']} "
            f"({best_row['score_pct']:.0f}% over {best_row['games']} games)."
        )

    return {
        "total_games": len(games),
        "white": white_rows,
        "black": black_rows,
        "best_opening": best_row,
        "worst_opening": worst_row if (best_row and worst_row and best_row is not worst_row) else None,
        "summary_lines": summary_lines,
    }
