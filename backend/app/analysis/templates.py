"""Deterministic templated one-line move explanations (3+ variants per situation)."""

import hashlib
from typing import Any


def _pick_variant(game_id: int, ply: int, variants: list[str]) -> str:
    """Select a variant deterministically across runs via SHA-256(game_id:ply)."""
    digest = hashlib.sha256(f"{game_id}:{ply}".encode("utf-8")).digest()
    idx = digest[0] % len(variants)
    return variants[idx]


def _format_eval_short(cp: int | None, mate: int | None) -> str:
    if mate is not None:
        if mate == 0:
            return "#"
        return f"#{mate}" if mate > 0 else f"-#{abs(mate)}"
    if cp is not None:
        return f"{cp / 100:+.2f}"
    return "0.00"


def _actor_labels(color: str, my_color: str | None) -> tuple[str, str, str]:
    """Return (subject, possessive, verb_be_past) for second-person or opponent phrasing."""
    if my_color is None:
        cap = "White" if color == "white" else "Black"
        return cap, f"{cap}'s", "was"
    if color == my_color:
        return "You", "Your", "were"
    return "Opponent", "Opponent's", "was"


def _describe_hung_piece(
    possessive: str,
    facts: dict[str, Any],
    best_san: str | None,
    game_id: int,
    ply: int,
) -> str:
    hanging = facts.get("hanging_mine_after") or []
    best_hint = f" {best_san} was safer." if best_san else ""
    if hanging:
        item = hanging[0]
        piece = item["piece"]
        sq = item["square"]
        attackers = item.get("attackers") or []
        if attackers:
            att = attackers[0]
            att_piece = att["piece"]
            att_sq = att["square"]
            if not item.get("defended"):
                return _pick_variant(
                    game_id,
                    ply,
                    [
                        f"{possessive} {piece} on {sq} was undefended and the {att_piece} on {att_sq} could take it.{best_hint}",
                        f"This left {possessive.lower()} {piece} on {sq} unprotected against the {att_piece} on {att_sq}.{best_hint}",
                        f"The {att_piece} on {att_sq} could capture {possessive.lower()} unguarded {piece} on {sq}.{best_hint}",
                    ],
                )
            return _pick_variant(
                game_id,
                ply,
                [
                    f"{possessive} {piece} on {sq} could be taken for a net loss by the {att_piece} on {att_sq}.{best_hint}",
                    f"The {att_piece} on {att_sq} wins material by capturing {possessive.lower()} {piece} on {sq}.{best_hint}",
                    f"Moving here leaves {possessive.lower()} {piece} on {sq} vulnerable to the lower-value {att_piece} on {att_sq}.{best_hint}",
                ],
            )
    return _pick_variant(
        game_id,
        ply,
        [
            f"A piece was left vulnerable to capture.{best_hint}",
            f"This leaves material undefended on the board.{best_hint}",
            f"This creates a loose piece that can be taken for a gain.{best_hint}",
        ],
    )


def _describe_tactic(
    subject: str,
    tactic_subtype: str | None,
    facts: dict[str, Any],
    best_san: str | None,
    game_id: int,
    ply: int,
) -> str:
    tactics = facts.get("tactics_after_reply") or {}
    best_hint = f" {best_san} avoided this." if best_san else ""

    if tactic_subtype == "fork" and tactics.get("forks"):
        fk = tactics["forks"][0]
        targets = fk.get("targets") or []
        if len(targets) >= 2:
            t1, t2 = targets[0], targets[1]
            return _pick_variant(
                game_id,
                ply,
                [
                    f"{subject} walked into a fork by the {fk['attacker']} on {fk['square']}, hitting {t1['piece']} on {t1['square']} and {t2['piece']} on {t2['square']}.{best_hint}",
                    f"This allows a {fk['attacker']} fork on {fk['square']} against the {t1['piece']} and {t2['piece']}.{best_hint}",
                    f"The {fk['attacker']} can land on {fk['square']} and fork the {t1['piece']} on {t1['square']} and {t2['piece']} on {t2['square']}.{best_hint}",
                ],
            )

    if tactic_subtype == "pin" and tactics.get("pins"):
        pin = tactics["pins"][0]
        return _pick_variant(
            game_id,
            ply,
            [
                f"{subject} allowed a pin by the {pin['pinner']} on {pin['pinner_square']} against the {pin['pinned_piece']} on {pin['pinned_square']}.{best_hint}",
                f"This walks into a pin on the {pin['pinned_piece']} at {pin['pinned_square']} in front of the {pin['behind_piece']}.{best_hint}",
                f"The {pin['pinner']} on {pin['pinner_square']} pins the {pin['pinned_piece']} on {pin['pinned_square']} to the {pin['behind_piece']}.{best_hint}",
            ],
        )

    if tactic_subtype == "skewer" and tactics.get("skewers"):
        sk = tactics["skewers"][0]
        return _pick_variant(
            game_id,
            ply,
            [
                f"{subject} walked into a skewer from the {sk['attacker']} on {sk['attacker_square']} through the {sk['front_piece']} to the {sk['behind_piece']}.{best_hint}",
                f"This permits a skewer against the {sk['front_piece']} on {sk['front_square']}, exposing the {sk['behind_piece']} behind it.{best_hint}",
                f"The {sk['attacker']} on {sk['attacker_square']} skewers the {sk['front_piece']} and wins the {sk['behind_piece']} on {sk['behind_square']}.{best_hint}",
            ],
        )

    if tactic_subtype == "discovered_attack" and tactics.get("discovered_attacks"):
        da = tactics["discovered_attacks"][0]
        return _pick_variant(
            game_id,
            ply,
            [
                f"{subject} walked into a discovered attack from the {da['slider']} on {da['slider_square']} against the {da['target_piece']} on {da['target_square']}.{best_hint}",
                f"This exposes the {da['target_piece']} on {da['target_square']} to a discovered attack by the {da['slider']} on {da['slider_square']}.{best_hint}",
                f"Moving away clears a line for the {da['slider']} on {da['slider_square']} to hit the {da['target_piece']} on {da['target_square']}.{best_hint}",
            ],
        )

    return _pick_variant(
        game_id,
        ply,
        [
            f"{subject} walked into a tactical reply.{best_hint}",
            f"This allows an immediate tactical shot.{best_hint}",
            f"Opponent gains a tactical resource in reply.{best_hint}",
        ],
    )


def render_move_template(
    *,
    game_id: int,
    ply: int,
    san: str,
    color: str,
    my_color: str | None,
    classification: str | None,
    blunder_category: str | None,
    missed_win: bool,
    opening_name: str | None,
    best_san: str | None,
    eval_after_cp: int | None,
    mate_after: int | None,
    facts: dict[str, Any],
) -> str:
    """Generate a deterministic, plain-voice one-liner for a single move."""
    subject, possessive, _ = _actor_labels(color, my_color)
    eval_str = _format_eval_short(eval_after_cp, mate_after)
    best_ref = best_san or "an alternative"
    tactic_subtype = (facts.get("tactic_subtype") if isinstance(facts, dict) else None)

    # 1. Book move
    if classification == "book":
        op_label = opening_name or "opening theory"
        return _pick_variant(
            game_id,
            ply,
            [
                f"Book move in the {op_label}.",
                f"Standard theory in the {op_label}.",
                f"{subject} stayed in established theory for the {op_label}.",
            ],
        )

    # 2. Checkmate delivered
    if facts.get("is_checkmate"):
        return _pick_variant(
            game_id,
            ply,
            [
                f"{subject} played {san} to deliver checkmate.",
                f"{san} finishes the game with checkmate.",
                f"{subject} closed out the game by checkmating with {san}.",
            ],
        )

    # 3. Missed mate
    if blunder_category == "missed_mate":
        return _pick_variant(
            game_id,
            ply,
            [
                f"{subject} missed a forced mate; {best_ref} forced checkmate.",
                f"{best_ref} led to a forced mate, whereas {san} lets the king escape ({eval_str}).",
                f"{subject} had a forced mate with {best_ref} instead of {san}.",
            ],
        )

    # 4. Missed win
    if missed_win:
        return _pick_variant(
            game_id,
            ply,
            [
                f"{subject} let a decisive advantage slip with {san} ({eval_str}); {best_ref} kept control.",
                f"{san} concedes much of the winning edge ({eval_str}); {best_ref} maintained the advantage.",
                f"Instead of {san} ({eval_str}), {best_ref} preserved a winning position.",
            ],
        )

    # 5. Errors (inaccuracy / mistake / blunder)
    if classification in ("inaccuracy", "mistake", "blunder"):
        if blunder_category == "hung_piece":
            return _describe_hung_piece(possessive, facts, best_san, game_id, ply)

        if blunder_category == "ignored_threat":
            threats = facts.get("newly_attacked_by_prev_move") or []
            if threats:
                th = threats[0]
                return _pick_variant(
                    game_id,
                    ply,
                    [
                        f"{subject} ignored the threat to {possessive.lower()} {th['piece']} on {th['square']}; {best_ref} addressed it.",
                        f"The previous move attacked {possessive.lower()} {th['piece']} on {th['square']}, and {san} left it unresolved; {best_ref} was needed.",
                        f"{possessive} {th['piece']} on {th['square']} remained under attack after {san}; {best_ref} protected it.",
                    ],
                )
            return _pick_variant(
                game_id,
                ply,
                [
                    f"{subject} did not answer the opponent's direct threat; {best_ref} met it.",
                    f"{san} leaves the previous threat unanswered; {best_ref} was better.",
                    f"Addressing the immediate threat with {best_ref} was stronger than {san}.",
                ],
            )

        if blunder_category == "missed_capture":
            return _pick_variant(
                game_id,
                ply,
                [
                    f"{subject} missed a material-winning capture with {best_ref} ({eval_str} after {san}).",
                    f"{best_ref} won material cleanly; {san} passed up the capture ({eval_str}).",
                    f"Instead of {san}, {best_ref} captured material with a clear gain.",
                ],
            )

        if blunder_category == "walked_into_tactic":
            return _describe_tactic(subject, tactic_subtype, facts, best_san, game_id, ply)

        if blunder_category == "back_rank":
            return _pick_variant(
                game_id,
                ply,
                [
                    f"{san} leaves the back rank vulnerable without escape squares; {best_ref} prevented it.",
                    f"Back-rank weakness allows a decisive invasion after {san}; {best_ref} was required.",
                    f"{subject} overlooked back-rank threats after {san}; {best_ref} kept the king safe.",
                ],
            )

        if blunder_category == "king_safety":
            return _pick_variant(
                game_id,
                ply,
                [
                    f"{san} leaves {possessive.lower()} king exposed to direct threats ({eval_str}); {best_ref} defended better.",
                    f"King safety deteriorates after {san} ({eval_str}); {best_ref} kept tighter cover.",
                    f"{subject} gave up key king protection with {san}; {best_ref} held the position.",
                ],
            )

        severity = classification
        article = "an" if severity == "inaccuracy" else "a"
        return _pick_variant(
            game_id,
            ply,
            [
                f"{san} is {article} {severity} ({eval_str}); Stockfish prefers {best_ref}.",
                f"{subject} played {san}, allowing {eval_str}, where {best_ref} kept the position tighter.",
                f"Rather than {san} ({eval_str}), {best_ref} was the stronger continuation.",
            ],
        )

    # 6. Normal / accurate moves by chess event
    if facts.get("is_castling"):
        side = facts.get("castling_side") or "kingside"
        return _pick_variant(
            game_id,
            ply,
            [
                f"{subject} castled {side} to tuck the king away and connect the rooks.",
                f"Castling {side} secures {possessive.lower()} king and activates the rook.",
                f"{subject} played {san}, bringing the king to safety on the {side}.",
            ],
        )

    if facts.get("is_check"):
        return _pick_variant(
            game_id,
            ply,
            [
                f"{subject} played {san}, giving check ({eval_str}).",
                f"{san} delivers check and keeps the initiative ({eval_str}).",
                f"{subject} tested the king with {san} ({eval_str}).",
            ],
        )

    if facts.get("is_trade"):
        cap = facts.get("captured_piece") or "piece"
        return _pick_variant(
            game_id,
            ply,
            [
                f"{subject} traded {cap}s with {san} ({eval_str}).",
                f"{san} exchanges {cap}s and simplifies the board ({eval_str}).",
                f"{subject} initiated a {cap} trade on {facts.get('to_square')} ({eval_str}).",
            ],
        )

    if facts.get("captured_piece"):
        cap = facts["captured_piece"]
        return _pick_variant(
            game_id,
            ply,
            [
                f"{subject} captured the {cap} on {facts.get('to_square')} with {san} ({eval_str}).",
                f"{san} removes the {cap} on {facts.get('to_square')} ({eval_str}).",
                f"{subject} took the {cap} with {san} ({eval_str}).",
            ],
        )

    if facts.get("development"):
        piece = facts.get("moved_piece", "piece")
        return _pick_variant(
            game_id,
            ply,
            [
                f"{subject} developed the {piece} to {facts.get('to_square')} ({eval_str}).",
                f"{san} brings the {piece} into active play ({eval_str}).",
                f"{subject} continued opening development with {san} ({eval_str}).",
            ],
        )

    return _pick_variant(
        game_id,
        ply,
        [
            f"{subject} played {san} ({eval_str}).",
            f"{san} keeps the position steady ({eval_str}).",
            f"{subject} continued cleanly with {san} ({eval_str}).",
        ],
    )
