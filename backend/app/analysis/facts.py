"""Deterministic python-chess fact extraction for each move in an analyzed game."""

from typing import Any

import chess

_PIECE_NAMES: dict[chess.PieceType, str] = {
    chess.PAWN: "pawn",
    chess.KNIGHT: "knight",
    chess.BISHOP: "bishop",
    chess.ROOK: "rook",
    chess.QUEEN: "queen",
    chess.KING: "king",
}

_PIECE_VALUES: dict[chess.PieceType, int] = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 100,
}

_CENTER_SQUARES = (chess.D4, chess.D5, chess.E4, chess.E5)
_SLIDERS = (chess.BISHOP, chess.ROOK, chess.QUEEN)


def _piece_name(piece_type: chess.PieceType) -> str:
    return _PIECE_NAMES[piece_type]


def _material_balance(board: chess.Board, perspective: chess.Color) -> int:
    """Return mover's material minus opponent's material (in pawn units)."""
    score = 0
    for pt in (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        val = _PIECE_VALUES[pt]
        score += val * (
            len(board.pieces(pt, perspective)) - len(board.pieces(pt, not perspective))
        )
    return score


def _center_control_count(board: chess.Board, color: chess.Color) -> int:
    """Count central squares occupied or attacked by `color`."""
    count = 0
    for sq in _CENTER_SQUARES:
        piece = board.piece_at(sq)
        if (piece is not None and piece.color == color) or board.is_attacked_by(color, sq):
            count += 1
    return count


def _attackers_info(board: chess.Board, attacker_color: chess.Color, sq: chess.Square) -> list[dict[str, Any]]:
    """Return attackers of `sq` sorted from lowest to highest piece value."""
    items: list[dict[str, Any]] = []
    for att_sq in board.attackers(attacker_color, sq):
        att_piece = board.piece_at(att_sq)
        if att_piece is None:
            continue
        items.append(
            {
                "piece": _piece_name(att_piece.piece_type),
                "square": chess.square_name(att_sq),
                "value": _PIECE_VALUES[att_piece.piece_type],
            }
        )
    items.sort(key=lambda item: item["value"])
    return items


def find_hanging_pieces(board: chess.Board, owner: chess.Color) -> list[dict[str, Any]]:
    """Find non-king pieces of `owner` that are undefended while attacked or capture-for-gain."""
    opponent = not owner
    results: list[dict[str, Any]] = []

    for sq, piece in board.piece_map().items():
        if piece.color != owner or piece.piece_type == chess.KING:
            continue
        attackers = _attackers_info(board, opponent, sq)
        if not attackers:
            continue
        defended = board.is_attacked_by(owner, sq)
        target_val = _PIECE_VALUES[piece.piece_type]
        lowest_att_val = attackers[0]["value"]

        if not defended:
            net_gain = target_val
        elif lowest_att_val < target_val:
            net_gain = target_val - lowest_att_val
        else:
            net_gain = 0

        if not defended or net_gain > 0:
            results.append(
                {
                    "piece": _piece_name(piece.piece_type),
                    "square": chess.square_name(sq),
                    "value": target_val,
                    "defended": defended,
                    "net_gain": net_gain,
                    "attackers": attackers,
                }
            )
    results.sort(key=lambda item: (-item["net_gain"], -item["value"], item["square"]))
    return results


def _find_newly_attacked_by_prev(
    board_before_prev: chess.Board | None,
    board_before: chess.Board,
    mover: chess.Color,
) -> list[dict[str, Any]]:
    """Find mover's pieces newly attacked (or newly losing) after opponent's previous move."""
    if board_before_prev is None:
        return []
    opponent = not mover
    newly_attacked: list[dict[str, Any]] = []

    for sq, piece in board_before.piece_map().items():
        if piece.color != mover or piece.piece_type == chess.KING:
            continue
        prev_piece = board_before_prev.piece_at(sq)
        was_attacked = (
            prev_piece is not None
            and prev_piece.color == mover
            and prev_piece.piece_type == piece.piece_type
            and board_before_prev.is_attacked_by(opponent, sq)
        )
        now_attackers = _attackers_info(board_before, opponent, sq)
        if not now_attackers:
            continue
        defended = board_before.is_attacked_by(mover, sq)
        target_val = _PIECE_VALUES[piece.piece_type]
        lowest_att = now_attackers[0]["value"]

        is_losing_now = (not defended) or (lowest_att < target_val)
        if not was_attacked and is_losing_now:
            newly_attacked.append(
                {
                    "piece": _piece_name(piece.piece_type),
                    "square": chess.square_name(sq),
                    "value": target_val,
                    "defended": defended,
                    "attackers": now_attackers,
                }
            )
        elif not was_attacked and piece.piece_type != chess.PAWN:
            newly_attacked.append(
                {
                    "piece": _piece_name(piece.piece_type),
                    "square": chess.square_name(sq),
                    "value": target_val,
                    "defended": defended,
                    "attackers": now_attackers,
                }
            )
    return newly_attacked


def _slider_rays_match(piece_type: chess.PieceType, df: int, dr: int) -> bool:
    if piece_type == chess.BISHOP:
        return abs(df) == abs(dr) and df != 0
    if piece_type == chess.ROOK:
        return (df == 0) != (dr == 0)
    if piece_type == chess.QUEEN:
        return (df == 0) != (dr == 0) or (abs(df) == abs(dr) and df != 0)
    return False


def _detect_pins_and_skewers(
    board: chess.Board,
    victim_color: chess.Color,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Detect absolute/relative pins and skewers against `victim_color`."""
    attacker_color = not victim_color
    pins: list[dict[str, Any]] = []
    skewers: list[dict[str, Any]] = []

    for sq, piece in board.piece_map().items():
        if piece.color != attacker_color or piece.piece_type not in _SLIDERS:
            continue
        sf, sr = chess.square_file(sq), chess.square_rank(sq)
        for df in (-1, 0, 1):
            for dr in (-1, 0, 1):
                if df == 0 and dr == 0:
                    continue
                if not _slider_rays_match(piece.piece_type, df, dr):
                    continue
                ray_pieces: list[tuple[chess.Square, chess.Piece]] = []
                f, r = sf + df, sr + dr
                while 0 <= f <= 7 and 0 <= r <= 7:
                    curr_sq = chess.square(f, r)
                    curr_p = board.piece_at(curr_sq)
                    if curr_p is not None:
                        ray_pieces.append((curr_sq, curr_p))
                        if len(ray_pieces) == 2:
                            break
                    f += df
                    r += dr

                if len(ray_pieces) < 2:
                    continue
                front_sq, front_p = ray_pieces[0]
                back_sq, back_p = ray_pieces[1]
                if front_p.color != victim_color or back_p.color != victim_color:
                    continue

                front_val = _PIECE_VALUES[front_p.piece_type]
                back_val = _PIECE_VALUES[back_p.piece_type]

                if back_p.piece_type == chess.KING or back_val > front_val:
                    pins.append(
                        {
                            "pinner": _piece_name(piece.piece_type),
                            "pinner_square": chess.square_name(sq),
                            "pinned_piece": _piece_name(front_p.piece_type),
                            "pinned_square": chess.square_name(front_sq),
                            "behind_piece": _piece_name(back_p.piece_type),
                            "behind_square": chess.square_name(back_sq),
                            "absolute": back_p.piece_type == chess.KING,
                        }
                    )
                elif front_p.piece_type == chess.KING or (
                    front_val > back_val and back_val >= 3
                ):
                    skewers.append(
                        {
                            "attacker": _piece_name(piece.piece_type),
                            "attacker_square": chess.square_name(sq),
                            "front_piece": _piece_name(front_p.piece_type),
                            "front_square": chess.square_name(front_sq),
                            "behind_piece": _piece_name(back_p.piece_type),
                            "behind_square": chess.square_name(back_sq),
                        }
                    )

    return pins, skewers


def _detect_tactics_on_reply(
    board_after: chess.Board,
    opp_reply_uci: str | None,
    mover_color: chess.Color,
) -> dict[str, Any]:
    """Detect fork, pin, skewer, discovered attack, back-rank, and king safety on opponent's reply."""
    empty: dict[str, Any] = {
        "forks": [],
        "pins": [],
        "skewers": [],
        "discovered_attacks": [],
        "back_rank_weakness": False,
        "king_safety_issue": False,
    }
    if not opp_reply_uci:
        return empty

    try:
        opp_move = chess.Move.from_uci(opp_reply_uci)
    except ValueError:
        return empty
    if opp_move not in board_after.legal_moves:
        return empty

    opp_color = not mover_color
    pins_before, skewers_before = _detect_pins_and_skewers(board_after, mover_color)

    board_reply = board_after.copy()
    board_reply.push(opp_move)

    # 1. Fork by the piece that just moved (`opp_move.to_square`)
    forks: list[dict[str, Any]] = []
    moved_opp_piece = board_reply.piece_at(opp_move.to_square)
    if moved_opp_piece is not None:
        att_val = _PIECE_VALUES[moved_opp_piece.piece_type]
        fork_targets: list[dict[str, Any]] = []
        for target_sq in board_reply.attacks(opp_move.to_square):
            tp = board_reply.piece_at(target_sq)
            if tp is None or tp.color != mover_color:
                continue
            t_val = _PIECE_VALUES[tp.piece_type]
            defended = board_reply.is_attacked_by(mover_color, target_sq)
            if tp.piece_type == chess.KING or t_val >= 5 or t_val > att_val or not defended:
                fork_targets.append(
                    {
                        "piece": _piece_name(tp.piece_type),
                        "square": chess.square_name(target_sq),
                        "value": t_val,
                    }
                )
        if len(fork_targets) >= 2:
            forks.append(
                {
                    "attacker": _piece_name(moved_opp_piece.piece_type),
                    "square": chess.square_name(opp_move.to_square),
                    "targets": fork_targets,
                }
            )

    # 2 & 3. Pins & skewers newly created or active after opponent's reply
    pins_after, skewers_after = _detect_pins_and_skewers(board_reply, mover_color)
    before_pin_keys = {
        (p["pinner_square"], p["pinned_square"], p["behind_square"]) for p in pins_before
    }
    new_pins = [
        p
        for p in pins_after
        if (p["pinner_square"], p["pinned_square"], p["behind_square"]) not in before_pin_keys
        or p["pinned_square"] == chess.square_name(opp_move.to_square)
        or any(
            chess.square_name(a) == opp_move.to_square
            for a in [opp_move.to_square]
            if board_reply.is_attacked_by(opp_color, chess.parse_square(p["pinned_square"]))
        )
    ]

    before_skewer_keys = {
        (s["attacker_square"], s["front_square"], s["behind_square"]) for s in skewers_before
    }
    new_skewers = [
        s
        for s in skewers_after
        if (s["attacker_square"], s["front_square"], s["behind_square"]) not in before_skewer_keys
    ]

    # 4. Discovered attacks: slider on square != opp_move.to_square newly attacks mover's piece via opp_move.from_square
    discovered_attacks: list[dict[str, Any]] = []
    for slider_sq, slider_piece in board_reply.piece_map().items():
        if (
            slider_piece.color != opp_color
            or slider_piece.piece_type not in _SLIDERS
            or slider_sq == opp_move.to_square
        ):
            continue
        for target_sq in board_reply.attacks(slider_sq):
            tp = board_reply.piece_at(target_sq)
            if tp is None or tp.color != mover_color:
                continue
            if tp.piece_type != chess.KING and _PIECE_VALUES[tp.piece_type] < 3:
                continue
            between = chess.between(slider_sq, target_sq)
            if (between & chess.BB_SQUARES[opp_move.from_square]) and not board_after.is_attacked_by(
                opp_color, target_sq
            ):
                discovered_attacks.append(
                    {
                        "slider": _piece_name(slider_piece.piece_type),
                        "slider_square": chess.square_name(slider_sq),
                        "target_piece": _piece_name(tp.piece_type),
                        "target_square": chess.square_name(target_sq),
                    }
                )

    # 5. Back-rank weakness: mover's king trapped on back rank while opponent checks or attacks back rank
    back_rank = 0 if mover_color == chess.WHITE else 7
    king_sq = board_reply.king(mover_color)
    back_rank_weakness = False
    if king_sq is not None and chess.square_rank(king_sq) == back_rank:
        forward_rank = 1 if mover_color == chess.WHITE else 6
        kf = chess.square_file(king_sq)
        has_luft = False
        for df in (-1, 0, 1):
            nf = kf + df
            if 0 <= nf <= 7:
                esc_sq = chess.square(nf, forward_rank)
                occ = board_reply.piece_at(esc_sq)
                if (occ is None or occ.color != mover_color) and not board_reply.is_attacked_by(
                    opp_color, esc_sq
                ):
                    has_luft = True
                    break
        if not has_luft:
            reply_on_back_rank = chess.square_rank(opp_move.to_square) == back_rank
            opp_has_major = bool(
                board_reply.pieces(chess.ROOK, opp_color)
                or board_reply.pieces(chess.QUEEN, opp_color)
            )
            if (board_reply.is_check() and reply_on_back_rank) or (
                opp_has_major and reply_on_back_rank
            ):
                back_rank_weakness = True

    # 6. King safety: exposed king zone attacked by >= 2 opponent pieces or check with attackers
    king_safety_issue = False
    if king_sq is not None:
        zone = chess.BB_KING_ATTACKS[king_sq] | chess.BB_SQUARES[king_sq]
        zone_attackers: set[chess.Square] = set()
        for z_sq in chess.SquareSet(zone):
            for att_sq in board_reply.attackers(opp_color, z_sq):
                zone_attackers.add(att_sq)
        if len(zone_attackers) >= 2 and (board_reply.is_check() or len(zone_attackers) >= 3):
            king_safety_issue = True

    return {
        "forks": forks,
        "pins": new_pins,
        "skewers": new_skewers,
        "discovered_attacks": discovered_attacks,
        "back_rank_weakness": back_rank_weakness,
        "king_safety_issue": king_safety_issue,
    }


def compute_clock_bucket(
    clock_remaining_ms: int | None,
    base_seconds: int | None,
) -> tuple[str | None, bool]:
    """Return (clock_bucket, time_pressure_flag) per docs/ARCHITECTURE.md."""
    if clock_remaining_ms is None or base_seconds is None or base_seconds <= 0:
        return None, False
    frac = clock_remaining_ms / (base_seconds * 1000.0)
    if frac > 0.40:
        return ">40%", False
    if frac >= 0.20:
        return "20-40%", False
    if frac >= 0.10:
        return "10-20%", False
    return "<10%", True


def _best_line_material_gain(
    board_before: chess.Board,
    mover: chess.Color,
    pv_ucis: list[str],
    plies: int = 3,
) -> int:
    """Return mover's material gain after replaying up to `plies` of the best PV."""
    if not pv_ucis:
        return 0
    sim = board_before.copy()
    start_bal = _material_balance(sim, mover)
    for uci in pv_ucis[:plies]:
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            break
        if mv not in sim.legal_moves:
            break
        sim.push(mv)
    return _material_balance(sim, mover) - start_bal


def extract_move_facts(
    *,
    fen_before: str,
    uci: str,
    ply: int,
    phase: str | None,
    best_uci: str | None,
    best_pv: list[str],
    opp_best_reply_uci: str | None,
    fen_before_prev: str | None = None,
    clock_remaining_ms: int | None = None,
    base_seconds: int | None = None,
) -> dict[str, Any]:
    """Compute structured chess facts for a single move using python-chess only."""
    board_before = chess.Board(fen_before)
    move = chess.Move.from_uci(uci)
    mover_color = board_before.turn
    moved_piece_obj = board_before.piece_at(move.from_square)
    moved_piece = _piece_name(moved_piece_obj.piece_type) if moved_piece_obj else "piece"

    is_capture = board_before.is_capture(move)
    captured_piece: str | None = None
    captured_value = 0
    if is_capture:
        if board_before.is_en_passant(move):
            captured_piece = "pawn"
            captured_value = 1
        else:
            cap_obj = board_before.piece_at(move.to_square)
            if cap_obj is not None:
                captured_piece = _piece_name(cap_obj.piece_type)
                captured_value = _PIECE_VALUES[cap_obj.piece_type]

    is_castling = board_before.is_castling(move)
    castling_side: str | None = None
    if is_castling:
        castling_side = "kingside" if board_before.is_kingside_castling(move) else "queenside"

    promotion = _piece_name(move.promotion) if move.promotion else None

    board_after = board_before.copy()
    board_after.push(move)

    is_check = board_after.is_check()
    is_checkmate = board_after.is_checkmate()

    moved_val = _PIECE_VALUES[moved_piece_obj.piece_type] if moved_piece_obj else 0
    is_trade = bool(
        is_capture
        and captured_value == moved_val
        and (
            captured_value >= 3
            or board_after.is_attacked_by(not mover_color, move.to_square)
        )
    )

    back_rank = 0 if mover_color == chess.WHITE else 7
    development = bool(
        (phase == "opening" or ply <= 20)
        and moved_piece_obj is not None
        and moved_piece_obj.piece_type in (chess.KNIGHT, chess.BISHOP)
        and chess.square_rank(move.from_square) == back_rank
        and chess.square_rank(move.to_square) != back_rank
    )

    center_before = _center_control_count(board_before, mover_color)
    center_after = _center_control_count(board_after, mover_color)

    mat_before = _material_balance(board_before, mover_color)
    mat_after = _material_balance(board_after, mover_color)

    hanging_mine_before = find_hanging_pieces(board_before, mover_color)
    hanging_mine_after = find_hanging_pieces(board_after, mover_color)
    hanging_theirs_before = find_hanging_pieces(board_before, not mover_color)
    hanging_theirs_after = find_hanging_pieces(board_after, not mover_color)

    board_before_prev = chess.Board(fen_before_prev) if fen_before_prev else None
    newly_attacked_by_prev = _find_newly_attacked_by_prev(
        board_before_prev,
        board_before,
        mover_color,
    )

    best_move_is_capture = False
    best_move_is_check = False
    if best_uci:
        try:
            best_mv = chess.Move.from_uci(best_uci)
            if best_mv in board_before.legal_moves:
                best_move_is_capture = board_before.is_capture(best_mv)
                best_move_is_check = board_before.gives_check(best_mv)
        except ValueError:
            pass

    best_gain_3ply = _best_line_material_gain(
        board_before,
        mover_color,
        best_pv if best_pv else ([best_uci] if best_uci else []),
        plies=3,
    )

    tactics = _detect_tactics_on_reply(board_after, opp_best_reply_uci, mover_color)
    clock_bucket, time_pressure = compute_clock_bucket(clock_remaining_ms, base_seconds)

    return {
        "moved_piece": moved_piece,
        "from_square": chess.square_name(move.from_square),
        "to_square": chess.square_name(move.to_square),
        "captured_piece": captured_piece,
        "is_trade": is_trade,
        "is_check": is_check,
        "is_checkmate": is_checkmate,
        "is_castling": is_castling,
        "castling_side": castling_side,
        "promotion": promotion,
        "development": development,
        "center_control": {
            "before": center_before,
            "after": center_after,
            "delta": center_after - center_before,
        },
        "material": {
            "before": mat_before,
            "after": mat_after,
            "swing": mat_after - mat_before,
        },
        "hanging_mine_before": hanging_mine_before,
        "hanging_mine_after": hanging_mine_after,
        "hanging_theirs_before": hanging_theirs_before,
        "hanging_theirs_after": hanging_theirs_after,
        "newly_attacked_by_prev_move": newly_attacked_by_prev,
        "best_move_is_capture": best_move_is_capture,
        "best_move_is_check": best_move_is_check,
        "best_line_material_gain_3ply": best_gain_3ply,
        "tactics_after_reply": tactics,
        "clock_bucket": clock_bucket,
        "time_pressure": time_pressure,
    }
