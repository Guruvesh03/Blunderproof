"""Hybrid beginner-friendly mistake coaching for Opening Practice moves.

Combines deterministic Stockfish evaluation + python-chess tactical fact extraction,
curated Academy/course notes, and optional validated LLM refinement for major mistakes.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import chess
from sqlalchemy.orm import Session

from app.analysis.classify import classify_move, detect_phase, eval_to_mover_win_pct, is_missed_win
from app.analysis.facts import extract_move_facts
from app.analysis.taxonomy import classify_blunder_category
from app.core.config import Settings, get_settings
from app.core.settings_store import read_runtime_settings
from app.db.models import OpeningsCatalog, Position, PracticeSession
from app.engine.base import EvalLine, Evaluator
from app.engine.cache import evaluate_with_cache
from app.engine.stockfish import StockfishError
from app.explain.validator import build_allowed_moves_for_position, validate_text_moves
from app.llm.client import LlmGateway
from app.openings.courses import load_all_courses, map_courses_by_family_id
from app.openings.tree import line_id_hash
from app.practice.service import PracticeValidationError

logger = logging.getLogger(__name__)

_COACH_WORTHY_CLASSES = frozenset({"inaccuracy", "mistake", "blunder", "missed_win"})
_LLM_WORTHY_CLASSES = frozenset({"mistake", "blunder", "missed_win"})


def _format_eval_str(cp: int | None, mate: int | None) -> str | None:
    if mate is not None:
        if mate == 0:
            return "Mate"
        return f"#{'+' if mate > 0 else '-'}{abs(mate)}"
    if cp is not None:
        pawns = cp / 100.0
        return f"{pawns:+.2f}"
    return None


def _uci_pv_to_san(fen: str, pv_ucis: list[str], max_plies: int = 4) -> list[str]:
    """Convert legal prefix of a UCI PV into readable SAN moves."""
    board = chess.Board(fen)
    sans: list[str] = []
    for uci in pv_ucis[:max_plies]:
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            break
        if mv not in board.legal_moves:
            break
        sans.append(board.san(mv))
        board.push(mv)
    return sans


def _cp_loss_for_mover(
    cp_before: int | None,
    cp_after: int | None,
    color: str,
) -> int | None:
    if cp_before is None or cp_after is None:
        return None
    before_m = cp_before if color == "white" else -cp_before
    after_m = cp_after if color == "white" else -cp_after
    return max(0, before_m - after_m)


def _find_book_note(session: PracticeSession, ply: int) -> str | None:
    """Look up a curated Academy course note matching the current variation and ply."""
    courses_map = map_courses_by_family_id(load_all_courses(include_drafts=False))
    for course in courses_map.get(session.family_id, []):
        for line in course.lines:
            if line_id_hash(line.moves) == session.variation_id:
                for note in line.notes:
                    if note.ply == ply and note.text.strip():
                        return note.text.strip()
                break
    return None


def _find_primer_mistake_tip(db: Session, family_id: str) -> str | None:
    """Return a short curated opening idea if a reviewed/draft primer exists."""
    entry = db.get(OpeningsCatalog, family_id)
    if entry is None or not entry.primer_json:
        return None
    try:
        data = json.loads(entry.primer_json)
    except ValueError:
        return None
    mistakes = data.get("mistakes") or []
    if mistakes and isinstance(mistakes[0], str) and mistakes[0].strip():
        return mistakes[0].strip()
    ideas = data.get("ideas") or []
    if ideas and isinstance(ideas[0], str) and ideas[0].strip():
        return ideas[0].strip()
    return None


def _piece_phrase(piece: str, square: str) -> str:
    return f"your {piece} on {square}"


def _format_opp_attacker(item: dict[str, Any]) -> str:
    attackers = item.get("attackers") or []
    if attackers:
        att = attackers[0]
        return f"their {att['piece']} on {att['square']}"
    return "an opponent piece"


def _join_targets(targets: list[dict[str, Any]]) -> str:
    if not targets:
        return "two of your pieces"
    parts = [f"your {t['piece']} on {t['square']}" for t in targets[:2]]
    return " and ".join(parts)


def _describe_moved_piece(facts: dict[str, Any], played_san: str) -> str:
    moved = facts.get("moved_piece", "piece")
    to_sq = facts.get("to_square", "")
    captured = facts.get("captured_piece")
    if facts.get("is_castling"):
        side = facts.get("castling_side") or "kingside"
        return f"You castled {side} ({played_san})."
    if captured:
        return f"You captured their {captured} on {to_sq} with your {moved} ({played_san})."
    if moved == "pawn":
        return f"You pushed your pawn to {to_sq} ({played_san})."
    return f"You moved your {moved} to {to_sq} ({played_san})."


def _build_better_move_sentence(
    best_san: str | None,
    pv_san: list[str],
    expected_san: str | None,
    is_deviation: bool,
) -> str:
    if is_deviation and expected_san:
        base = f"The target opening move here is {expected_san}."
        if best_san and best_san != expected_san:
            pv_hint = f" (for example: {' '.join(pv_san[:3])})" if len(pv_san) >= 2 else ""
            return f"{base} Engine-wise, {best_san} was the strongest move{pv_hint}."
        if pv_san:
            return f"{base} It stays right on track with the variation ({' '.join(pv_san[:3])})."
        return base
    if best_san:
        if len(pv_san) >= 2:
            return f"A stronger option was {best_san}, continuing {' '.join(pv_san[:3])}."
        return f"A stronger option was {best_san}."
    return "Look for a safer move that keeps your pieces defended and limits your opponent's counterplay."


def _build_deterministic_fields(
    *,
    played_san: str,
    played_uci: str,
    classification: str,
    is_deviation: bool,
    expected_san: str | None,
    best_san: str | None,
    pv_san: list[str],
    opp_reply_san: str | None,
    win_pct_loss: float,
    facts: dict[str, Any],
    category: str | None,
    tactic_subtype: str | None,
    book_note: str | None,
    primer_tip: str | None,
    variation_name: str,
    opening_name: str,
) -> dict[str, Any]:
    """Compose clear 5-part beginner-friendly coaching text and board highlight squares."""
    highlight: list[str] = []
    if len(played_uci) >= 4:
        highlight.append(played_uci[2:4])

    moved_desc = _describe_moved_piece(facts, played_san)
    severity_word = (
        "big mistake"
        if classification == "blunder"
        else "mistake"
        if classification in ("mistake", "missed_win")
        else "inaccuracy"
    )
    loss_str = f"about {win_pct_loss:.0f}%" if win_pct_loss >= 1 else "a noticeable share"

    # Case 1: Opening deviation WITHOUT a tactical/engine error
    if is_deviation and classification not in _COACH_WORTHY_CLASSES:
        headline = f"Left {variation_name}: played {played_san}"
        what_happened = (
            f"{moved_desc} That move is legal and reasonable, but it steps outside the {variation_name} line."
        )
        why_mistake = (
            f"In {opening_name}, the goal of this drill is to build muscle memory for the expected move "
            f"{expected_san or 'in the variation'}."
            + (f" Note: {book_note}" if book_note else "")
        )
        what_missed = (
            f"Playing {expected_san} keeps you inside the planned opening structure and avoids improvising early."
            if expected_san
            else "Sticking to the planned line keeps your middlegame plans familiar."
        )
        better_move = _build_better_move_sentence(best_san, pv_san, expected_san, True)
        takeaway = (
            primer_tip
            or f"Pause for one second on the opening move order and verify whether {expected_san or 'the book move'} fits your plan."
        )
        return {
            "headline": headline,
            "what_happened": what_happened,
            "why_mistake": why_mistake,
            "what_missed": what_missed,
            "better_move": better_move,
            "takeaway": takeaway,
            "highlight_squares": highlight,
            "source": "book" if (book_note or primer_tip) else "template",
        }

    # Case 2: Engine-detected mistake/blunder/inaccuracy (with optional deviation overlay)
    if category == "missed_mate":
        headline = f"Missed checkmate with {played_san}"
        what_happened = f"{moved_desc} You still have a strong position or had a forced checkmate available."
        why_mistake = (
            f"You missed a forced checkmate sequence, turning a guaranteed win into a longer fight "
            f"(dropping {loss_str} winning chances)."
        )
        what_missed = (
            f"Starting with {best_san} kept the opponent's king trapped with no escape."
            if best_san
            else "Your opponent's king had very few escape squares and could be mated immediately."
        )
        takeaway = "When the enemy king looks boxed in, scan checks first before playing quiet moves."

    elif category == "hung_piece":
        hanging = [h for h in facts.get("hanging_mine_after", []) if h.get("net_gain", 0) > 0]
        target = hanging[0] if hanging else None
        if target:
            highlight.append(target["square"])
            attackers = target.get("attackers") or []
            if attackers:
                highlight.append(attackers[0]["square"])
            t_phrase = _piece_phrase(target["piece"], target["square"])
            att_phrase = _format_opp_attacker(target)
            def_word = "under-defended" if target.get("defended") else "undefended"
            headline = f"Left {t_phrase} {def_word}"
            what_happened = f"{moved_desc} However, this leaves {t_phrase} {def_word}."
            why_mistake = (
                f"It gives your opponent a clean chance to win material with {att_phrase} "
                f"(losing {loss_str} winning chances)."
            )
            reply_part = f" (for example with {opp_reply_san})" if opp_reply_san else ""
            what_missed = f"Your opponent can now capture {t_phrase} using {att_phrase}{reply_part}."
        else:
            headline = f"Hung material with {played_san}"
            what_happened = f"{moved_desc} This left one of your pieces vulnerable to capture."
            why_mistake = f"Dropping a piece without compensation is a {severity_word} (about -{win_pct_loss:.0f} win%)."
            what_missed = (
                f"Your opponent can answer with {opp_reply_san} to win material."
                if opp_reply_san
                else "Your opponent gains an easy material advantage."
            )
        takeaway = "Before letting go of a piece, check if any of your pieces are undefended or attacked by a cheaper piece."

    elif category == "ignored_threat":
        threats = facts.get("newly_attacked_by_prev_move") or []
        hanging_sq = {h["square"] for h in facts.get("hanging_mine_after", [])}
        unresolved = [t for t in threats if t["square"] in hanging_sq]
        item = unresolved[0] if unresolved else (threats[0] if threats else None)
        if item:
            highlight.append(item["square"])
            t_phrase = _piece_phrase(item["piece"], item["square"])
            att_phrase = _format_opp_attacker(item)
            headline = f"Ignored threat against {t_phrase}"
            what_happened = f"{moved_desc} Meanwhile, {t_phrase} was already under attack by {att_phrase}."
            why_mistake = (
                f"Ignoring that threat lets your opponent take material for free "
                f"(a {severity_word} costing {loss_str} winning chances)."
            )
            what_missed = (
                f"Your opponent's previous move aimed directly at {t_phrase}"
                + (f" and they can follow up with {opp_reply_san}." if opp_reply_san else ".")
            )
        else:
            headline = f"Missed opponent threat with {played_san}"
            what_happened = f"{moved_desc} That didn't deal with your opponent's last threat."
            why_mistake = f"Leaving their attack unanswered gives them the initiative ({loss_str} win% lost)."
            what_missed = (
                f"Watch for {opp_reply_san} on the next move."
                if opp_reply_san
                else "Identify what your opponent's last move attacks before choosing your own."
            )
        takeaway = "After every opponent move, ask yourself one quick question: 'What are they attacking now?'"

    elif category == "missed_capture":
        hanging_theirs = facts.get("hanging_theirs_before") or []
        if hanging_theirs:
            opp_t = hanging_theirs[0]
            highlight.append(opp_t["square"])
            opp_phrase = f"their {opp_t['piece']} on {opp_t['square']}"
            headline = f"Missed free capture on {opp_t['square']}"
            what_happened = f"{moved_desc} However, {opp_phrase} was available to win."
            why_mistake = (
                f"Passing up free material let your opponent off the hook ({loss_str} winning chances lost)."
            )
            what_missed = (
                f"Capturing with {best_san} would have picked up {opp_phrase} or won decisive material."
                if best_san
                else f"You could have taken advantage of {opp_phrase}."
            )
        else:
            headline = f"Missed winning capture with {played_san}"
            what_happened = f"{moved_desc} There was a tactical capture available instead."
            why_mistake = f"Skipping that capture gave up a real advantage ({loss_str} win% lost)."
            what_missed = (
                f"Playing {best_san} won material immediately."
                if best_san
                else "There was a profitable capture you could play right away."
            )
        takeaway = "Scan all checks, captures, and threats each turn — free pieces disappear quickly."

    elif category == "walked_into_tactic":
        tactics = facts.get("tactics_after_reply") or {}
        if tactic_subtype == "fork" and tactics.get("forks"):
            fk = tactics["forks"][0]
            highlight.append(fk["square"])
            for t in fk.get("targets", [])[:2]:
                highlight.append(t["square"])
            t_desc = _join_targets(fk.get("targets", []))
            headline = f"Allowed a {fk['attacker']} fork"
            what_happened = f"{moved_desc} This stepped into a fork setup."
            why_mistake = (
                f"A fork means one piece attacks two targets at the same time — you can usually only save one "
                f"(costing {loss_str} winning chances)."
            )
            fk_fallback = f"their {fk['attacker']} to {fk['square']}"
            what_missed = (
                f"Your opponent can play {opp_reply_san or fk_fallback} "
                f"to attack {t_desc} together."
            )
            takeaway = "Keep valuable pieces off squares where a single knight, pawn, or queen can attack both at once."
        elif tactic_subtype == "pin" and tactics.get("pins"):
            pn = tactics["pins"][0]
            highlight.extend([pn["pinner_square"], pn["pinned_square"], pn["behind_square"]])
            headline = f"Walked into a pin on {pn['pinned_square']}"
            what_happened = f"{moved_desc} This allowed a pin along the line to your {pn['behind_piece']}."
            why_mistake = (
                f"A pin traps your {pn['pinned_piece']} in front of your {pn['behind_piece']} on {pn['behind_square']} "
                f"— moving it loses the more valuable piece behind it ({loss_str} win% lost)."
            )
            what_missed = (
                f"Your opponent's {pn['pinner']} can line up on your {pn['pinned_piece']} on {pn['pinned_square']}."
            )
            takeaway = "Watch diagonals, files, and ranks where an enemy bishop, rook, or queen lines up with your king or queen."
        elif tactic_subtype == "skewer" and tactics.get("skewers"):
            sk = tactics["skewers"][0]
            highlight.extend([sk["attacker_square"], sk["front_square"], sk["behind_square"]])
            headline = f"Walked into a skewer on {sk['front_square']}"
            what_happened = f"{moved_desc} This exposed two pieces along the same line."
            why_mistake = (
                f"A skewer forces your valuable {sk['front_piece']} to move, leaving your {sk['behind_piece']} "
                f"behind it to be captured ({loss_str} win% lost)."
            )
            what_missed = f"Your opponent's {sk['attacker']} hits your {sk['front_piece']} through to {sk['behind_square']}."
            takeaway = "Avoid lining your king and queen or rooks up on the same open file or diagonal."
        elif tactic_subtype == "discovered_attack" and tactics.get("discovered_attacks"):
            da = tactics["discovered_attacks"][0]
            highlight.extend([da["slider_square"], da["target_square"]])
            headline = "Walked into a discovered attack"
            what_happened = f"{moved_desc} That lined up a hidden attack behind an opponent piece."
            why_mistake = (
                f"When their front piece moves, it uncovers a sudden attack from their {da['slider']} on "
                f"{da['slider_square']} against your {da['target_piece']} on {da['target_square']} "
                f"({loss_str} win% lost)."
            )
            what_missed = (
                f"Watch for {opp_reply_san}, which opens up the {da['slider']} attack."
                if opp_reply_san
                else f"Their {da['slider']} on {da['slider_square']} is eyeing your {da['target_piece']}."
            )
            takeaway = "Check whether your opponent has a long-range piece hiding behind one of their own pieces."
        else:
            headline = f"Walked into a tactic with {played_san}"
            what_happened = f"{moved_desc} This created a tactical target for your opponent."
            why_mistake = f"Your opponent gained a forcing sequence that costs about {win_pct_loss:.0f}% winning chances."
            what_missed = (
                f"Their strong reply is {opp_reply_san}."
                if opp_reply_san
                else "Your opponent has a strong forcing reply."
            )
            takeaway = "Pause after any move that loosens your king, queen, or undefended pieces."

    elif category == "back_rank":
        headline = f"Back-rank weakness after {played_san}"
        what_happened = f"{moved_desc} Your king remains trapped behind its own pawns on the back rank."
        why_mistake = (
            f"Without an escape square (often called 'luft'), an enemy rook or queen reaching the back rank "
            f"can deliver check or checkmate ({loss_str} win% lost)."
        )
        what_missed = (
            f"Your opponent threatens {opp_reply_san} against your cramped king."
            if opp_reply_san
            else "Keep an eye on rooks and queens invading the back rank."
        )
        takeaway = "When major pieces are on the board, think about giving your king a breathing square early."

    elif category == "king_safety":
        headline = f"Weakened king safety with {played_san}"
        what_happened = f"{moved_desc} That loosened the shelter around your king."
        why_mistake = (
            f"With several opponent pieces aiming near your king, giving up defenders makes it much harder "
            f"to stay safe ({loss_str} win% lost)."
        )
        what_missed = (
            f"Your opponent can follow up strongly with {opp_reply_san}."
            if opp_reply_san
            else "Your opponent can build direct pressure against your king."
        )
        takeaway = "Be careful moving pawns in front of your castled king while enemy pieces are still active."

    else:
        if is_deviation:
            headline = f"Off-line {severity_word}: {played_san}"
            what_happened = (
                f"{moved_desc} This both left the {variation_name} line and lost {loss_str} winning chances."
            )
        else:
            headline = f"{classification.replace('_', ' ').title()}: {played_san}"
            what_happened = f"{moved_desc} In this position, it was a {severity_word}."
        why_mistake = (
            f"It made your position noticeably worse (about -{win_pct_loss:.0f} win%)"
            + (f", giving your opponent comfortable play with {opp_reply_san}." if opp_reply_san else ".")
        )
        if is_deviation and expected_san:
            what_missed = (
                f"Following {expected_san} kept the game balanced and matched your opening study."
                + (f" Note: {book_note}" if book_note else "")
            )
        else:
            what_missed = (
                f"A more active reply like {best_san} kept better control of the center and piece coordination."
                if best_san
                else "There was a more accurate move that kept your pieces coordinated."
            )
        takeaway = (
            book_note
            or primer_tip
            or "Before choosing a move, compare it with one calm developing or defending alternative."
        )

    if is_deviation and expected_san and category not in (None, "other"):
        why_mistake = f"It also left {variation_name} (expected {expected_san}). " + why_mistake

    better_move = _build_better_move_sentence(best_san, pv_san, expected_san, is_deviation)
    source = "book" if (is_deviation and book_note) else "template"

    return {
        "headline": headline,
        "what_happened": what_happened,
        "why_mistake": why_mistake,
        "what_missed": what_missed,
        "better_move": better_move,
        "takeaway": takeaway,
        "highlight_squares": list(dict.fromkeys(highlight)),
        "source": source,
    }


def _try_llm_refine(
    db: Session,
    *,
    env_settings: Settings,
    fen_before: str,
    played_uci: str,
    played_san: str,
    best_san: str | None,
    pv_ucis: list[str],
    pv_san: list[str],
    opp_reply_uci: str | None,
    classification: str,
    win_pct_loss: float,
    category: str | None,
    deterministic: dict[str, Any],
    gateway: LlmGateway | None,
) -> dict[str, Any] | None:
    """Optionally refine a major mistake explanation via LlmGateway with strict move validation."""
    gw = gateway or LlmGateway(settings=env_settings)
    if not gw.has_configured_provider():
        return None

    runtime = read_runtime_settings(db, env_settings)
    extra_lines: list[list[str]] = []
    if pv_ucis:
        extra_lines.append(pv_ucis)
    if opp_reply_uci:
        extra_lines.append([opp_reply_uci])
    allowed = build_allowed_moves_for_position(
        fen_before,
        played_uci=played_uci,
        extra_lines_ucis=extra_lines,
    )

    facts_summary = {
        "played_move": played_san,
        "best_move": best_san,
        "best_line_san": pv_san[:4],
        "classification": classification,
        "win_pct_loss": round(win_pct_loss, 1),
        "category": category or "other",
        "draft": {
            "what_happened": deterministic["what_happened"],
            "why_mistake": deterministic["why_mistake"],
            "what_missed": deterministic["what_missed"],
            "better_move": deterministic["better_move"],
            "takeaway": deterministic["takeaway"],
        },
        "student_level": runtime.my_rating_label or "beginner/intermediate",
    }

    messages = [
        {
            "role": "system",
            "content": (
                "You are a warm, clear chess coach explaining one mistake to a developing player. "
                "Write plain, beginner-friendly English. Only mention chess moves supplied in the facts. "
                "Return strict JSON with keys: what_happened, why_mistake, what_missed, better_move, takeaway. "
                "Each value should be 1-2 short sentences."
            ),
        },
        {
            "role": "user",
            "content": f"Rewrite this structured coaching draft clearly without inventing moves:\n{json.dumps(facts_summary)}",
        },
    ]

    required_keys = ("what_happened", "why_mistake", "what_missed", "better_move", "takeaway")

    def _validate_coach_json(data: dict[str, Any]) -> bool:
        for k in required_keys:
            val = data.get(k)
            if not isinstance(val, str) or not val.strip():
                return False
        combined = " ".join(str(data[k]) for k in required_keys)
        return validate_text_moves(combined, allowed)

    completion = gw.complete_json(db, messages, validate_fn=_validate_coach_json)
    if completion is None:
        return None

    return {
        "what_happened": str(completion.data["what_happened"]).strip(),
        "why_mistake": str(completion.data["why_mistake"]).strip(),
        "what_missed": str(completion.data["what_missed"]).strip(),
        "better_move": str(completion.data["better_move"]).strip(),
        "takeaway": str(completion.data["takeaway"]).strip(),
        "source": "coach",
        "provider": completion.provider,
        "model": completion.model,
    }


def _cache_uploaded_evals(db: Session, evaluations: list[Any] | None) -> dict[str, list[EvalLine]]:
    """Persist optional browser WASM evals into positions table and return FEN-keyed map."""
    eval_map: dict[str, list[EvalLine]] = {}
    for item in evaluations or []:
        depth = int(item.depth or 12)
        lines = [
            EvalLine(move_uci=ln.move_uci, cp=ln.cp, mate=ln.mate, pv=list(ln.pv))
            for ln in item.lines
        ]
        if not lines:
            continue
        payload = json.dumps([ln.to_dict() for ln in lines])
        existing = db.get(Position, (item.fen, depth))
        if existing is not None:
            existing.multipv_json = payload
        else:
            db.add(Position(fen=item.fen, depth=depth, multipv_json=payload))
        eval_map[item.fen] = lines
    if eval_map:
        db.commit()
    return eval_map


def coach_practice_move(
    db: Session,
    session_id: int,
    *,
    ply: int | None = None,
    use_llm: bool = False,
    evaluator: Evaluator | None = None,
    browser_evaluations: list[Any] | None = None,
    gateway: LlmGateway | None = None,
    env_settings: Settings | None = None,
) -> dict[str, Any]:
    """Evaluate one user move inside a practice session and return coaching only if warranted."""
    session = db.get(PracticeSession, session_id)
    if session is None:
        raise LookupError(f"Practice session #{session_id} not found.")

    moves: list[dict[str, Any]] = json.loads(session.moves_json or "[]")
    if not moves:
        raise PracticeValidationError("No moves have been played in this session yet.")

    if ply is None:
        target = next((m for m in reversed(moves) if m.get("color") == session.user_side), None)
        if target is None:
            raise PracticeValidationError("No user move found to evaluate.")
    else:
        target = next((m for m in moves if m.get("ply") == ply), None)
        if target is None:
            raise LookupError(f"Ply {ply} not found in practice session #{session_id}.")
        if target.get("color") != session.user_side:
            raise PracticeValidationError("Coaching feedback is generated for user moves only.")

    cfg = env_settings or get_settings()
    gw = gateway or LlmGateway(settings=cfg)
    llm_available = gw.has_configured_provider()

    entry = db.get(OpeningsCatalog, session.family_id)
    opening_name = entry.name if entry else session.family_id

    move_ply = int(target["ply"])
    fen_before = str(target["fen_before"])
    fen_after = str(target["fen_after"])
    played_uci = str(target["uci"])
    played_san = str(target["san"])
    is_deviation = target.get("source") == "user_deviation"
    expected_san = target.get("expected_san")
    color = str(target["color"])
    turn_before_white = color == "white"

    # Find previous move FEN (for ignored_threat detection)
    prev_move = next((m for m in moves if int(m["ply"]) == move_ply - 1), None)
    fen_before_prev = str(prev_move["fen_before"]) if prev_move else None

    uploaded_map = _cache_uploaded_evals(db, browser_evaluations)

    def _get_lines(fen: str, multipv: int) -> list[EvalLine]:
        if fen in uploaded_map:
            return uploaded_map[fen]
        if evaluator is not None:
            return evaluate_with_cache(db, evaluator, fen, depth=10, multipv=multipv)
        return []

    before_lines: list[EvalLine] = []
    after_lines: list[EvalLine] = []
    analysis_available = False
    try:
        before_lines = _get_lines(fen_before, 2)
        after_lines = _get_lines(fen_after, 1)
        analysis_available = bool(before_lines and after_lines)
    except StockfishError:
        analysis_available = False
        before_lines = []
        after_lines = []

    book_note = _find_book_note(session, move_ply)
    primer_tip = _find_primer_mistake_tip(db, session.family_id)

    # Graceful path when no engine evaluation is available
    if not analysis_available:
        if not is_deviation:
            return {
                "session_id": session.id,
                "ply": move_ply,
                "should_coach": False,
                "analysis_available": False,
                "classification": "unknown",
                "is_deviation": False,
                "expected_san": expected_san,
                "played_san": played_san,
                "played_uci": played_uci,
                "llm_available": llm_available,
            }
        fields = _build_deterministic_fields(
            played_san=played_san,
            played_uci=played_uci,
            classification="deviation",
            is_deviation=True,
            expected_san=expected_san,
            best_san=None,
            pv_san=[],
            opp_reply_san=None,
            win_pct_loss=0.0,
            facts=extract_move_facts(
                fen_before=fen_before,
                uci=played_uci,
                ply=move_ply,
                phase=detect_phase(fen_before, move_ply),
                best_uci=None,
                best_pv=[],
                opp_best_reply_uci=None,
                fen_before_prev=fen_before_prev,
            ),
            category=None,
            tactic_subtype=None,
            book_note=book_note,
            primer_tip=primer_tip,
            variation_name=session.variation_name,
            opening_name=opening_name,
        )
        return {
            "session_id": session.id,
            "ply": move_ply,
            "should_coach": True,
            "analysis_available": False,
            "classification": "deviation",
            "is_deviation": True,
            "expected_san": expected_san,
            "played_san": played_san,
            "played_uci": played_uci,
            "llm_available": False,
            **fields,
        }

    top_before = before_lines[0]
    top_after = after_lines[0]
    win_before = eval_to_mover_win_pct(
        top_before.cp,
        top_before.mate,
        mover_color=color,
        turn_after_is_white=turn_before_white,
    )
    win_after = eval_to_mover_win_pct(
        top_after.cp,
        top_after.mate,
        mover_color=color,
        turn_after_is_white=not turn_before_white,
    )
    win_loss = round(max(0.0, win_before - win_after), 1)
    cp_loss = _cp_loss_for_mover(top_before.cp, top_after.cp, color)

    raw_cls = classify_move(
        win_before,
        win_after,
        is_best_move=(top_before.move_uci == played_uci),
        is_book=False,
    )
    missed = is_missed_win(win_before, win_after, is_book=False)
    classification = "missed_win" if (missed and raw_cls != "blunder") else raw_cls

    # Quiet return for good/excellent/best moves without opening deviations
    if classification not in _COACH_WORTHY_CLASSES and not is_deviation:
        return {
            "session_id": session.id,
            "ply": move_ply,
            "should_coach": False,
            "analysis_available": True,
            "classification": classification,
            "is_deviation": False,
            "expected_san": expected_san,
            "played_san": played_san,
            "played_uci": played_uci,
            "win_pct_loss": win_loss,
            "cp_loss": cp_loss,
            "eval_before_str": _format_eval_str(top_before.cp, top_before.mate),
            "eval_after_str": _format_eval_str(top_after.cp, top_after.mate),
            "llm_available": llm_available,
        }

    best_uci = top_before.move_uci or None
    best_san: str | None = None
    if best_uci:
        try:
            b_pos = chess.Board(fen_before)
            best_san = b_pos.san(chess.Move.from_uci(best_uci))
        except ValueError:
            best_san = None
    pv_ucis = list(top_before.pv or ([best_uci] if best_uci else []))
    pv_san = _uci_pv_to_san(fen_before, pv_ucis, max_plies=4)

    opp_reply_uci = top_after.move_uci or None
    opp_reply_san: str | None = None
    if opp_reply_uci:
        try:
            a_pos = chess.Board(fen_after)
            opp_reply_san = a_pos.san(chess.Move.from_uci(opp_reply_uci))
        except ValueError:
            opp_reply_san = None

    phase = detect_phase(fen_before, move_ply)
    facts = extract_move_facts(
        fen_before=fen_before,
        uci=played_uci,
        ply=move_ply,
        phase=phase,
        best_uci=best_uci,
        best_pv=pv_ucis,
        opp_best_reply_uci=opp_reply_uci,
        fen_before_prev=fen_before_prev,
    )

    taxonomy_cls = "mistake" if classification == "missed_win" else classification
    category, tactic_subtype = classify_blunder_category(
        classification=taxonomy_cls,
        color=color,
        my_color=session.user_side,
        mate_before=top_before.mate,
        mate_after=top_after.mate,
        facts=facts,
        opp_reply_uci=opp_reply_uci,
        fen_after=fen_after,
    )

    # Display 'deviation' label when the move was fine objectively but left the line
    display_cls = (
        "deviation" if (is_deviation and classification not in _COACH_WORTHY_CLASSES) else classification
    )

    det_fields = _build_deterministic_fields(
        played_san=played_san,
        played_uci=played_uci,
        classification=display_cls,
        is_deviation=is_deviation,
        expected_san=expected_san,
        best_san=best_san,
        pv_san=pv_san,
        opp_reply_san=opp_reply_san,
        win_pct_loss=win_loss,
        facts=facts,
        category=category,
        tactic_subtype=tactic_subtype,
        book_note=book_note,
        primer_tip=primer_tip,
        variation_name=session.variation_name,
        opening_name=opening_name,
    )

    provider: str | None = None
    model: str | None = None
    if use_llm and classification in _LLM_WORTHY_CLASSES and llm_available:
        refined = _try_llm_refine(
            db,
            env_settings=cfg,
            fen_before=fen_before,
            played_uci=played_uci,
            played_san=played_san,
            best_san=best_san,
            pv_ucis=pv_ucis,
            pv_san=pv_san,
            opp_reply_uci=opp_reply_uci,
            classification=classification,
            win_pct_loss=win_loss,
            category=category,
            deterministic=det_fields,
            gateway=gw,
        )
        if refined is not None:
            provider = refined.pop("provider", None)
            model = refined.pop("model", None)
            det_fields.update(refined)

    return {
        "session_id": session.id,
        "ply": move_ply,
        "should_coach": True,
        "analysis_available": True,
        "classification": display_cls,
        "is_deviation": is_deviation,
        "expected_san": expected_san,
        "played_san": played_san,
        "played_uci": played_uci,
        "best_san": best_san,
        "best_uci": best_uci,
        "pv_san": pv_san,
        "win_pct_loss": win_loss,
        "cp_loss": cp_loss,
        "eval_before_str": _format_eval_str(top_before.cp, top_before.mate),
        "eval_after_str": _format_eval_str(top_after.cp, top_after.mate),
        "blunder_category": category,
        "tactic_subtype": tactic_subtype,
        "provider": provider,
        "model": model,
        "llm_available": llm_available and classification in _LLM_WORTHY_CLASSES,
        **det_fields,
    }
