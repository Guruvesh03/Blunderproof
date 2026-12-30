"""Cross-game blunder pattern aggregation and rule-based training focus."""

from collections import Counter, defaultdict
import json
import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.analysis.clock import PHASES, compute_clock_stats
from app.core.config import Settings, get_settings
from app.core.settings_store import read_runtime_settings
from app.db.models import Explanation, Game, Move
from app.explain.prompts import PROMPT_VERSION, build_coach_system_prompt
from app.explain.service import compute_input_hash
from app.explain.validator import build_allowed_moves_for_position, validate_text_moves
from app.llm.client import LlmGateway

logger = logging.getLogger(__name__)

MIN_GAMES_FOR_PATTERNS = 8


def extract_opening_family(opening_name: str | None, eco: str | None) -> str:
    """Reduce a full opening variation name to its opening family."""
    raw = (opening_name or "").strip()
    if raw:
        for sep in (":", ","):
            if sep in raw:
                raw = raw.split(sep, 1)[0].strip()
        return raw
    if eco:
        return eco.strip()
    return "Unknown"


def _move_win_pct_lost(move: Move) -> float:
    if move.win_pct_before is None or move.win_pct_after is None:
        return 0.0
    return max(0.0, float(move.win_pct_before) - float(move.win_pct_after))


def _parse_facts(move: Move) -> dict[str, Any]:
    if not move.facts_json:
        return {}
    try:
        parsed = json.loads(move.facts_json)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _category_label(category: str) -> str:
    return category.replace("_", " ")


def _detect_recurring_motifs(
    error_records: list[tuple[Game, Move, dict[str, Any], float]],
) -> list[dict[str, Any]]:
    """Detect repeated hung piece types, repeated squares, and repeated tactic sub-types."""
    if not error_records:
        return []

    hung_piece_games: dict[str, set[int]] = defaultdict(set)
    hung_piece_counts: Counter[str] = Counter()

    square_games: dict[str, set[int]] = defaultdict(set)
    square_counts: Counter[str] = Counter()

    tactic_games: dict[str, set[int]] = defaultdict(set)
    tactic_counts: Counter[str] = Counter()

    phase_counts: Counter[str] = Counter()

    for game, move, facts, _loss in error_records:
        phase = move.phase or ("opening" if move.ply <= 20 else "middlegame")
        phase_counts[phase] += 1

        hanging_after = facts.get("hanging_mine_after") or []
        seen_pieces_in_move: set[str] = set()
        for item in hanging_after:
            if int(item.get("net_gain", 0)) <= 0:
                continue
            piece = str(item.get("piece") or "")
            sq = str(item.get("square") or "")
            if piece and piece not in seen_pieces_in_move:
                hung_piece_counts[piece] += 1
                hung_piece_games[piece].add(game.id)
                seen_pieces_in_move.add(piece)
            if sq:
                square_counts[sq] += 1
                square_games[sq].add(game.id)

        tactic_sub = facts.get("tactic_subtype")
        if tactic_sub:
            tactic_counts[str(tactic_sub)] += 1
            tactic_games[str(tactic_sub)].add(game.id)

        tactics = facts.get("tactics_after_reply") or {}
        for fk in tactics.get("forks") or []:
            sq = str(fk.get("square") or "")
            if sq:
                square_counts[sq] += 1
                square_games[sq].add(game.id)

    motifs: list[dict[str, Any]] = []

    for piece, count in hung_piece_counts.most_common(2):
        g_count = len(hung_piece_games[piece])
        if count >= 2:
            motifs.append(
                {
                    "kind": "hung_piece_type",
                    "key": piece,
                    "count": count,
                    "games_count": g_count,
                    "category": "hung_piece",
                    "sentence": (
                        f"You left a {piece} undefended or vulnerable {count} times "
                        f"across {g_count} game{'s' if g_count != 1 else ''}."
                    ),
                }
            )

    for tactic, count in tactic_counts.most_common(2):
        g_count = len(tactic_games[tactic])
        if count >= 2:
            label = tactic.replace("_", " ")
            motifs.append(
                {
                    "kind": "tactic_type",
                    "key": tactic,
                    "count": count,
                    "games_count": g_count,
                    "category": "walked_into_tactic",
                    "sentence": (
                        f"You walked into a {label} {count} times "
                        f"across {g_count} game{'s' if g_count != 1 else ''}."
                    ),
                }
            )

    for sq, count in square_counts.most_common(2):
        g_count = len(square_games[sq])
        if count >= 2 and g_count >= 2:
            motifs.append(
                {
                    "kind": "square",
                    "key": sq,
                    "count": count,
                    "games_count": g_count,
                    "category": None,
                    "sentence": (
                        f"Errors repeatedly involved square {sq} ({count} times across {g_count} games)."
                    ),
                }
            )

    total_errors = sum(phase_counts.values())
    if total_errors >= 3:
        top_phase, top_phase_cnt = phase_counts.most_common(1)[0]
        share = round((top_phase_cnt / total_errors) * 100.0, 1)
        if share >= 45.0:
            motifs.append(
                {
                    "kind": "phase_cluster",
                    "key": top_phase,
                    "count": top_phase_cnt,
                    "games_count": len({g.id for g, _, _, _ in error_records}),
                    "category": None,
                    "sentence": (
                        f"{share:.0f}% of your inaccuracies, mistakes, and blunders occurred in the {top_phase} "
                        f"({top_phase_cnt} of {total_errors})."
                    ),
                }
            )

    return motifs


def compute_patterns_stats(db: Session, *, last: int = 25) -> dict[str, Any]:
    """Aggregate blunder categories, phase/color/opening rates, trends, and motifs over last N games."""
    recent_games = list(
        db.scalars(
            select(Game)
            .options(selectinload(Game.moves))
            .order_by(Game.played_at.desc().nulls_last(), Game.id.desc())
            .limit(last)
        ).all()
    )

    analyzed_games = [g for g in recent_games if g.analysis_status == "done"]
    included_games = [g for g in analyzed_games if g.my_color is not None]

    # Accumulators
    cat_stats: dict[str, dict[str, Any]] = {}
    cat_examples: dict[str, list[dict[str, Any]]] = defaultdict(list)

    phase_stats: dict[str, dict[str, Any]] = {
        p: {"moves": 0, "inaccuracies": 0, "mistakes": 0, "blunders": 0, "win_pct_lost": 0.0}
        for p in PHASES
    }
    color_stats: dict[str, dict[str, Any]] = {
        "white": {
            "games": 0,
            "wins": 0,
            "losses": 0,
            "draws": 0,
            "moves": 0,
            "errors": 0,
            "accuracies": [],
        },
        "black": {
            "games": 0,
            "wins": 0,
            "losses": 0,
            "draws": 0,
            "moves": 0,
            "errors": 0,
            "accuracies": [],
        },
    }
    opening_stats: dict[str, dict[str, Any]] = {}

    total_errors = 0  # mistakes + blunders
    total_inaccuracies = 0
    error_records: list[tuple[Game, Move, dict[str, Any], float]] = []
    trend_points: list[dict[str, Any]] = []

    for game in included_games:
        my_color = game.my_color
        assert my_color in ("white", "black")

        c_bucket = color_stats[my_color]
        c_bucket["games"] += 1
        if game.result == "win":
            c_bucket["wins"] += 1
        elif game.result == "loss":
            c_bucket["losses"] += 1
        elif game.result == "draw":
            c_bucket["draws"] += 1
        if game.accuracy_me is not None:
            c_bucket["accuracies"].append(float(game.accuracy_me))

        family = extract_opening_family(game.opening_name, game.eco)
        op = opening_stats.setdefault(
            family,
            {
                "family": family,
                "eco": game.eco,
                "games": 0,
                "wins": 0,
                "losses": 0,
                "draws": 0,
                "moves": 0,
                "errors": 0,
                "inaccuracies": 0,
                "win_pct_lost": 0.0,
            },
        )
        op["games"] += 1
        if not op["eco"] and game.eco:
            op["eco"] = game.eco
        if game.result == "win":
            op["wins"] += 1
        elif game.result == "loss":
            op["losses"] += 1
        elif game.result == "draw":
            op["draws"] += 1

        game_errors = 0
        moves = sorted(game.moves, key=lambda m: m.ply)
        for m in moves:
            if m.color != my_color:
                continue

            phase = m.phase or ("opening" if m.ply <= 20 else "middlegame")
            if phase not in phase_stats:
                phase = "middlegame"

            phase_stats[phase]["moves"] += 1
            c_bucket["moves"] += 1
            op["moves"] += 1

            if m.classification in ("inaccuracy", "mistake", "blunder"):
                loss = _move_win_pct_lost(m)
                facts = _parse_facts(m)
                error_records.append((game, m, facts, loss))

                if m.classification == "inaccuracy":
                    total_inaccuracies += 1
                    phase_stats[phase]["inaccuracies"] += 1
                    op["inaccuracies"] += 1
                else:
                    total_errors += 1
                    game_errors += 1
                    c_bucket["errors"] += 1
                    op["errors"] += 1
                    if m.classification == "mistake":
                        phase_stats[phase]["mistakes"] += 1
                    else:
                        phase_stats[phase]["blunders"] += 1

                phase_stats[phase]["win_pct_lost"] += loss
                op["win_pct_lost"] += loss

                cat = m.blunder_category or "other"
                entry = cat_stats.setdefault(
                    cat,
                    {
                        "category": cat,
                        "count": 0,
                        "inaccuracies": 0,
                        "mistakes": 0,
                        "blunders": 0,
                        "total_win_pct_lost": 0.0,
                    },
                )
                entry["count"] += 1
                if m.classification == "inaccuracy":
                    entry["inaccuracies"] += 1
                elif m.classification == "mistake":
                    entry["mistakes"] += 1
                else:
                    entry["blunders"] += 1
                entry["total_win_pct_lost"] += loss

                cat_examples[cat].append(
                    {
                        "game_id": game.id,
                        "ply": m.ply,
                        "move_number": (m.ply + 1) // 2,
                        "color": m.color,
                        "san": m.san,
                        "best_san": m.best_san,
                        "classification": m.classification,
                        "blunder_category": cat,
                        "win_pct_lost": round(loss, 1),
                        "opening_name": game.opening_name,
                        "played_at": game.played_at.isoformat() if game.played_at else None,
                        "template_text": m.template_text,
                    }
                )

        trend_points.append(
            {
                "game_id": game.id,
                "played_at": game.played_at.isoformat() if game.played_at else None,
                "my_color": my_color,
                "result": game.result,
                "opening_name": game.opening_name or family,
                "accuracy_me": round(game.accuracy_me, 1) if game.accuracy_me is not None else None,
                "errors": game_errors,
            }
        )

    # Chronological order (oldest -> newest) for accuracy trend chart
    trend_points.reverse()
    acc_values = [pt["accuracy_me"] for pt in trend_points if pt["accuracy_me"] is not None]
    avg_accuracy = round(sum(acc_values) / len(acc_values), 1) if acc_values else None

    blunder_categories = []
    for entry in cat_stats.values():
        cnt = entry["count"]
        tot_loss = round(entry["total_win_pct_lost"], 1)
        blunder_categories.append(
            {
                "category": entry["category"],
                "count": cnt,
                "inaccuracies": entry["inaccuracies"],
                "mistakes": entry["mistakes"],
                "blunders": entry["blunders"],
                "total_win_pct_lost": tot_loss,
                "avg_win_pct_lost": round(entry["total_win_pct_lost"] / cnt, 1) if cnt > 0 else 0.0,
            }
        )
    blunder_categories.sort(key=lambda r: (-r["total_win_pct_lost"], -r["count"], r["category"]))

    by_phase = []
    for p in PHASES:
        ps = phase_stats[p]
        errs = ps["mistakes"] + ps["blunders"]
        rate = round((errs / ps["moves"]) * 100.0, 1) if ps["moves"] > 0 else 0.0
        by_phase.append(
            {
                "phase": p,
                "moves": ps["moves"],
                "inaccuracies": ps["inaccuracies"],
                "mistakes": ps["mistakes"],
                "blunders": ps["blunders"],
                "errors": errs,
                "error_rate_pct": rate,
                "total_win_pct_lost": round(ps["win_pct_lost"], 1),
            }
        )

    by_color = []
    for clr in ("white", "black"):
        cs = color_stats[clr]
        rate = round((cs["errors"] / cs["moves"]) * 100.0, 1) if cs["moves"] > 0 else 0.0
        avg_c_acc = (
            round(sum(cs["accuracies"]) / len(cs["accuracies"]), 1) if cs["accuracies"] else None
        )
        by_color.append(
            {
                "color": clr,
                "games": cs["games"],
                "wins": cs["wins"],
                "losses": cs["losses"],
                "draws": cs["draws"],
                "moves": cs["moves"],
                "errors": cs["errors"],
                "error_rate_pct": rate,
                "avg_accuracy": avg_c_acc,
            }
        )

    by_opening = []
    for op in opening_stats.values():
        g_cnt = op["games"]
        score_pct = (
            round(((op["wins"] + 0.5 * op["draws"]) / g_cnt) * 100.0, 1) if g_cnt > 0 else 0.0
        )
        err_rate = round((op["errors"] / op["moves"]) * 100.0, 1) if op["moves"] > 0 else 0.0
        by_opening.append(
            {
                "family": op["family"],
                "eco": op["eco"],
                "games": g_cnt,
                "wins": op["wins"],
                "losses": op["losses"],
                "draws": op["draws"],
                "score_pct": score_pct,
                "moves": op["moves"],
                "errors": op["errors"],
                "inaccuracies": op["inaccuracies"],
                "error_rate_pct": err_rate,
                "total_win_pct_lost": round(op["win_pct_lost"], 1),
            }
        )
    by_opening.sort(key=lambda r: (-r["games"], -r["errors"], r["family"]))

    num_inc = len(included_games)
    clock_stats = compute_clock_stats(db, last=last)
    recurring_motifs = _detect_recurring_motifs(error_records)

    return {
        "coverage": {
            "requested_last": last,
            "recent_games_found": len(recent_games),
            "analyzed_games": len(analyzed_games),
            "included_games": num_inc,
            "min_games_recommended": MIN_GAMES_FOR_PATTERNS,
            "label": f"{num_inc} of your last {len(recent_games)} games analyzed",
        },
        "errors_per_game": round(total_errors / num_inc, 2) if num_inc > 0 else 0.0,
        "all_errors_per_game": (
            round((total_errors + total_inaccuracies) / num_inc, 2) if num_inc > 0 else 0.0
        ),
        "total_errors": total_errors,
        "total_inaccuracies": total_inaccuracies,
        "blunder_categories": blunder_categories,
        "by_phase": by_phase,
        "by_color": by_color,
        "by_opening": by_opening,
        "by_clock_bucket": clock_stats["buckets"],
        "clock_summary": clock_stats,
        "accuracy_trend": trend_points,
        "average_accuracy": avg_accuracy,
        "recurring_motifs": recurring_motifs,
        "_examples_by_category": dict(cat_examples),
    }


def _select_secondary_item(patterns: dict[str, Any]) -> dict[str, Any] | None:
    clock = patterns["clock_summary"]
    share_under_10 = float(clock["error_share_under_10pct"]["share_pct"])
    flag_losses = int(clock["time_trouble_and_lost_on_time_games"])
    included_clock = int(clock["coverage"]["included_games"])

    time_trouble_material = included_clock >= 3 and (share_under_10 >= 25.0 or flag_losses >= 1)

    # Check opening leak (>= 2 games and score <= 40% or >= 2 opening errors with >= 10% rate)
    opening_leak = None
    for op in patterns["by_opening"]:
        if op["games"] >= 2 and (
            op["score_pct"] <= 40.0 or (op["errors"] >= 2 and op["error_rate_pct"] >= 10.0)
        ):
            opening_leak = op
            break

    if time_trouble_material and (
        opening_leak is None or share_under_10 >= 30.0 or flag_losses >= 2
    ):
        return {
            "kind": "time_trouble",
            "title": "Time trouble under 10% clock",
            "detail": (
                f"{share_under_10:.1f}% of your mistakes and blunders happened under 10% clock remaining"
                + (f", with {flag_losses} loss(es) on time." if flag_losses > 0 else ".")
            ),
        }

    if opening_leak is not None:
        return {
            "kind": "opening_leak",
            "title": f"Opening leak in {opening_leak['family']}",
            "detail": (
                f"You scored {opening_leak['score_pct']:.1f}% across {opening_leak['games']} games "
                f"in the {opening_leak['family']} ({opening_leak['errors']} mistakes/blunders)."
            ),
        }

    return None


def _maybe_generate_focus_paragraph(
    db: Session,
    *,
    focus_payload: dict[str, Any],
    evidence_moves: list[dict[str, Any]],
    gateway: LlmGateway | None,
    env_settings: Settings,
) -> str | None:
    gw = gateway or LlmGateway(settings=env_settings)
    if not gw.has_configured_provider():
        return None

    input_hash = compute_input_hash("focus", focus_payload)
    cached = db.scalar(select(Explanation).where(Explanation.input_hash == input_hash))
    if cached is not None:
        return cached.text

    runtime = read_runtime_settings(db, env_settings)
    allowed_moves: set[str] = set()
    for ev in evidence_moves:
        mv = db.scalar(select(Move).where(Move.game_id == ev["game_id"], Move.ply == ev["ply"]))
        if mv is not None:
            allowed_moves.update(build_allowed_moves_for_position(mv.fen_before, played_uci=mv.uci))

    messages = [
        {"role": "system", "content": build_coach_system_prompt(runtime.my_rating_label)},
        {
            "role": "user",
            "content": (
                "Write one concise 2-3 sentence coaching paragraph explaining the player's top "
                "recurring priority and how to address it in blitz games. Return strict JSON "
                'matching {"paragraph": string}.\n'
                f"Focus data:\n{json.dumps(focus_payload, indent=2)}"
            ),
        },
    ]

    def _validate(data: dict[str, Any]) -> bool:
        para = data.get("paragraph")
        if not isinstance(para, str) or not para.strip():
            return False
        if not allowed_moves:
            return True
        return validate_text_moves(para, allowed_moves)

    completion = gw.complete_json(db, messages, validate_fn=_validate)
    if completion is None:
        return None

    paragraph = str(completion.data["paragraph"]).strip()
    row = Explanation(
        game_id=None,
        ply=None,
        kind="focus",
        provider=completion.provider,
        model=completion.model,
        prompt_version=PROMPT_VERSION,
        input_hash=input_hash,
        text=paragraph,
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
        db.commit()
    except Exception:
        db.rollback()
    return paragraph


def compute_focus_recommendation(
    db: Session,
    *,
    last: int = 25,
    include_llm: bool = True,
    gateway: LlmGateway | None = None,
    env_settings: Settings | None = None,
) -> dict[str, Any]:
    """Build the rule-based 'one thing to work on' recommendation with 3 concrete examples."""
    cfg = env_settings or get_settings()
    patterns = compute_patterns_stats(db, last=last)
    categories = patterns["blunder_categories"]
    coverage = patterns["coverage"]

    if not categories:
        return {
            "coverage": coverage,
            "primary_category": None,
            "headline": "Analyze more games to identify your highest-cost blunder pattern.",
            "reason": (
                f"{coverage['label']}. Analyze games with mistakes or blunders to generate a focus."
            ),
            "total_win_pct_lost": 0.0,
            "error_count": 0,
            "secondary": None,
            "evidence": [],
            "coach_paragraph": None,
        }

    top = categories[0]
    cat_key = top["category"]
    cat_label = _category_label(cat_key)

    examples_raw = patterns["_examples_by_category"].get(cat_key, [])
    examples_sorted = sorted(
        examples_raw,
        key=lambda e: (-e["win_pct_lost"], -e["game_id"], e["ply"]),
    )
    evidence = examples_sorted[:3]

    secondary = _select_secondary_item(patterns)

    headline = f"Prioritize {cat_label} errors."
    reason = (
        f"{cat_label.capitalize()} errors cost {top['total_win_pct_lost']:.1f}% total win probability "
        f"across {top['count']} move{'s' if top['count'] != 1 else ''} "
        f"(averaging {top['avg_win_pct_lost']:.1f}% lost per error)."
    )

    coach_paragraph: str | None = None
    if include_llm:
        focus_payload = {
            "primary_category": cat_key,
            "count": top["count"],
            "total_win_pct_lost": top["total_win_pct_lost"],
            "secondary": secondary,
            "evidence": [
                {
                    "game_id": ev["game_id"],
                    "ply": ev["ply"],
                    "san": ev["san"],
                    "best_san": ev["best_san"],
                    "win_pct_lost": ev["win_pct_lost"],
                }
                for ev in evidence
            ],
        }
        coach_paragraph = _maybe_generate_focus_paragraph(
            db,
            focus_payload=focus_payload,
            evidence_moves=evidence,
            gateway=gateway,
            env_settings=cfg,
        )

    return {
        "coverage": coverage,
        "primary_category": cat_key,
        "headline": headline,
        "reason": reason,
        "total_win_pct_lost": top["total_win_pct_lost"],
        "error_count": top["count"],
        "secondary": secondary,
        "evidence": evidence,
        "coach_paragraph": coach_paragraph,
    }
