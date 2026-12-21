"""Tactical motif detection, static exchange evaluation and error themes.

All functions here are pure python-chess board operations and are safe to run
inside worker processes.
"""
from __future__ import annotations

import chess

PIECE_VAL = {
    chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330,
    chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 10000,
}
PIECE_NAME = {
    chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop",
    chess.ROOK: "rook", chess.QUEEN: "queen", chess.KING: "king",
}

_ROOK_DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1)]
_BISHOP_DIRS = [(1, 1), (1, -1), (-1, 1), (-1, -1)]


def piece_value(piece) -> int:
    return PIECE_VAL.get(piece.piece_type, 0) if piece is not None else 0


def material(board: chess.Board, color: bool) -> int:
    total = 0
    for pt in (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        total += (board.pieces(pt, color).mask.bit_count()) * PIECE_VAL[pt]
    return total


# ----------------------------------------------------------------------------
# Static exchange evaluation
# ----------------------------------------------------------------------------
def _see_capture(board: chess.Board, sq: int, side: bool, victim_val: int) -> int:
    """Value the side to move can win by starting a capture sequence on sq."""
    attackers = board.attackers(side, sq).mask
    if not attackers:
        return 0
    best_sq = None
    best_val = 10**9
    for a in chess.scan_forward(attackers):
        p = board.piece_at(a)
        v = PIECE_VAL[p.piece_type]
        if v < best_val:
            best_val = v
            best_sq = a
    b2 = board.copy(stack=False)
    mv = chess.Move(best_sq, sq)
    p = b2.piece_at(best_sq)
    next_val = best_val
    if p.piece_type == chess.PAWN and chess.square_rank(sq) in (0, 7):
        mv = chess.Move(best_sq, sq, promotion=chess.QUEEN)
        next_val = PIECE_VAL[chess.QUEEN]
    b2.push(mv)
    return victim_val - _see_capture(b2, sq, not side, next_val)


def capture_gain(board: chess.Board, move: chess.Move) -> int:
    """SEE value of a capture (0 for quiet moves). Board.turn is the mover."""
    piece = board.piece_at(move.from_square)
    if piece is None:
        return 0
    if board.is_en_passant(move):
        victim_val = PIECE_VAL[chess.PAWN]
    else:
        cap = board.piece_at(move.to_square)
        if cap is None:
            return 0
        victim_val = PIECE_VAL[cap.piece_type]
    b2 = board.copy(stack=False)
    try:
        b2.push(move)
    except Exception:
        return 0
    new_val = PIECE_VAL[move.promotion] if move.promotion else PIECE_VAL[piece.piece_type]
    return victim_val - _see_capture(b2, move.to_square, b2.turn, new_val)


def loose_pieces_fast(board: chess.Board, color: bool) -> list[dict]:
    """Pieces of `color` that are attacked and insufficiently defended."""
    enemy = not color
    out = []
    for sq in chess.scan_forward(board.occupied_co[color]):
        p = board.piece_at(sq)
        if p is None or p.piece_type == chess.KING:
            continue
        attackers = board.attackers(enemy, sq).mask
        if not attackers:
            continue
        att_vals = [PIECE_VAL[board.piece_at(a).piece_type] for a in chess.scan_forward(attackers)]
        min_att = min(att_vals)
        pv = PIECE_VAL[p.piece_type]
        defenders = board.attackers(color, sq).mask
        ndef = defenders.bit_count()
        if min_att == 100 and pv == 100 and ndef == 0:
            continue  # pawn for pawn is not losing material
        if ndef == 0:
            loose = True
        elif min_att < pv and pv - min_att >= 100:
            loose = True
        elif len(att_vals) > ndef and min_att <= pv and pv >= 300:
            loose = True
        else:
            loose = False
        if loose:
            out.append({
                "sq": sq, "piece": p.piece_type, "value": pv,
                "defended": ndef > 0, "attackers": len(att_vals),
            })
    return out


def pv_material_delta(board: chess.Board, moves_uci: list[str], mover_color: bool, max_plies: int = 10) -> int:
    """Net material balance change for mover_color after playing moves_uci from board."""
    prof = pv_material_profile(board, moves_uci, mover_color, max_plies=max_plies)
    return prof[-1] if prof else 0


def pv_material_profile(board: chess.Board, moves_uci: list[str], mover_color: bool, max_plies: int = 8) -> list[int]:
    """Material balance for mover_color after each ply of a line (vs before)."""
    b = board.copy(stack=False)
    before = material(b, mover_color) - material(b, not mover_color)
    deltas: list[int] = []
    for u in moves_uci[:max_plies]:
        try:
            mv = chess.Move.from_uci(u)
        except Exception:
            break
        if mv not in b.legal_moves:
            break
        b.push(mv)
        deltas.append((material(b, mover_color) - material(b, not mover_color)) - before)
    return deltas


def is_sacrifice_profile(deltas: list[int], threshold: int = -180) -> bool:
    """True when the mover ends the PV horizon material down (a real sacrifice)."""
    return bool(deltas) and min(deltas) <= threshold and deltas[-1] <= threshold


def reply_material_gain(board_after: chess.Board, reply_uci: str | None) -> int:
    """SEE gain for the side to move if `reply_uci` captures; 0 otherwise."""
    if not reply_uci:
        return 0
    try:
        mv = chess.Move.from_uci(reply_uci)
    except Exception:
        return 0
    if not board_after.is_capture(mv):
        return 0
    try:
        return max(0, capture_gain(board_after, mv))
    except Exception:
        return 0


# ----------------------------------------------------------------------------
# Geometric helpers
# ----------------------------------------------------------------------------
def find_pins(board: chess.Board, by_color: bool) -> list[tuple[int, int]]:
    """Return (pinned_sq, slider_sq) for enemy pieces absolutely pinned to their king."""
    enemy = not by_color
    king_sq = board.king(enemy)
    res: list[tuple[int, int]] = []
    if king_sq is None:
        return res
    sliders = (
        board.pieces(chess.QUEEN, by_color).mask
        | board.pieces(chess.ROOK, by_color).mask
        | board.pieces(chess.BISHOP, by_color).mask
    )
    for sq in chess.scan_forward(sliders):
        pt = board.piece_at(sq).piece_type
        dirs: list[tuple[int, int]] = []
        if pt in (chess.QUEEN, chess.ROOK):
            dirs += _ROOK_DIRS
        if pt in (chess.QUEEN, chess.BISHOP):
            dirs += _BISHOP_DIRS
        for df, dr in dirs:
            f = chess.square_file(sq) + df
            r = chess.square_rank(sq) + dr
            first = None
            while 0 <= f < 8 and 0 <= r < 8:
                s = chess.square(f, r)
                p = board.piece_at(s)
                if p is not None:
                    if first is None:
                        if p.color == by_color or p.piece_type == chess.KING:
                            break
                        first = s
                    else:
                        if p.color == enemy and p.piece_type == chess.KING:
                            res.append((first, sq))
                        break
                f += df
                r += dr
    return res


# ----------------------------------------------------------------------------
# Motif description of a single move
# ----------------------------------------------------------------------------
def describe_move(board: chess.Board, move: chess.Move | None, pv_material_after: int | None = None) -> dict:
    """Return tags describing tactical motifs of `move` played from `board`.

    `pv_material_after` is the net material delta for the mover over the PV
    following the move (used to recognise sound/unsound sacrifices).
    """
    if move is None:
        return {"tags": [], "capture_gain": None, "san": None}
    mover = board.turn
    enemy = not mover
    piece = board.piece_at(move.from_square)
    if piece is None:
        return {"tags": [], "capture_gain": None, "san": None}
    ptype = piece.piece_type
    tags: list[str] = []

    try:
        san = board.san(move)
    except Exception:
        san = move.uci()
    is_capture = board.is_capture(move)
    try:
        gives_check = board.gives_check(move)
    except Exception:
        gives_check = False
    b2 = board.copy(stack=False)
    b2.push(move)
    checkmate = b2.is_checkmate()

    # --- Captures / SEE ------------------------------------------------------
    gain = None
    if is_capture:
        try:
            gain = capture_gain(board, move)
        except Exception:
            gain = 0
        if gain is not None:
            if gain <= -150:
                tags.append("Sacrifice")
            if gain >= 100:
                tags.append("Winning capture")
                cap_sq = move.to_square
                defenders = board.attackers(enemy, cap_sq).mask if not board.is_en_passant(move) else 0
                if defenders == 0:
                    tags.append("Hanging piece")
                else:
                    tags.append("Loose piece")

    if pv_material_after is not None and pv_material_after <= -180:
        if "Sacrifice" not in tags:
            tags.append("Sacrifice")

    if move.promotion:
        tags.append("Underpromotion" if move.promotion != chess.QUEEN else "Promotion")
    if board.is_castling(move):
        tags.append("Castling")
    if board.is_en_passant(move):
        tags.append("En passant")

    # --- Check / mate tags ---------------------------------------------------
    if checkmate:
        tags.append("Checkmate")
    elif gives_check:
        tags.append("Check")

    king_sq = b2.king(enemy)
    if checkmate and king_sq is not None:
        k_rank = chess.square_rank(king_sq)
        if (enemy == chess.WHITE and k_rank == 0) or (enemy == chess.BLACK and k_rank == 7):
            if ptype in (chess.ROOK, chess.QUEEN) and chess.square_rank(move.to_square) == k_rank:
                tags.append("Back-rank mate")
        if ptype == chess.KNIGHT:
            smothered = True
            for nb in chess.scan_forward(chess.BB_KING_ATTACKS[king_sq]):
                p = b2.piece_at(nb)
                if p is None or p.color != enemy:
                    smothered = False
                    break
            if smothered:
                tags.append("Smothered mate")

    # --- Fork ----------------------------------------------------------------
    if ptype != chess.KING:
        fork_targets = []
        attacked = b2.attacks(move.to_square).mask & b2.occupied_co[enemy]
        for tsq in chess.scan_forward(attacked):
            tp = b2.piece_at(tsq)
            if tp is None:
                continue
            if tp.piece_type == chess.KING:
                fork_targets.append((tsq, 10000, "king"))
                continue
            val = PIECE_VAL[tp.piece_type]
            defended = bool(b2.attackers(enemy, tsq).mask)
            if val > PIECE_VAL[ptype] or (not defended and val >= 300):
                fork_targets.append((tsq, val, PIECE_NAME[tp.piece_type]))
        if len(fork_targets) >= 2:
            tags.append("Fork")
            has_king = any(t[2] == "king" for t in fork_targets)
            has_heavy = any(t[2] in ("queen", "rook") for t in fork_targets)
            if has_king and has_heavy:
                tags.append("Royal fork")

    # --- Pin -----------------------------------------------------------------
    try:
        pins_after = find_pins(b2, mover)
        if pins_after:
            pins_before = find_pins(board, mover)
            if any(p not in pins_before for p in pins_after):
                tags.append("Pin")
    except Exception:
        pass

    # --- Skewer --------------------------------------------------------------
    if gives_check and king_sq is not None and ptype in (chess.QUEEN, chess.ROOK, chess.BISHOP):
        df = chess.square_file(king_sq) - chess.square_file(move.to_square)
        dr = chess.square_rank(king_sq) - chess.square_rank(move.to_square)
        if ptype == chess.ROOK and (df == 0 or dr == 0) or ptype == chess.BISHOP and abs(df) == abs(dr) or ptype == chess.QUEEN and (df == 0 or dr == 0 or abs(df) == abs(dr)):
            sf = 1 if df > 0 else -1 if df < 0 else 0
            sr = 1 if dr > 0 else -1 if dr < 0 else 0
            f = chess.square_file(king_sq) + sf
            r = chess.square_rank(king_sq) + sr
            while 0 <= f < 8 and 0 <= r < 8:
                p = b2.piece_at(chess.square(f, r))
                if p is not None:
                    if p.color == enemy:
                        tags.append("Skewer")
                    break
                f += sf
                r += sr

    # --- Discovered attack / check ------------------------------------------
    try:
        occ_enemy = b2.occupied_co[enemy]
        sliders = (
            (b2.pieces(chess.QUEEN, mover).mask | b2.pieces(chess.ROOK, mover).mask | b2.pieces(chess.BISHOP, mover).mask)
            & ~chess.BB_SQUARES[move.to_square]
        )
        disc_found = None
        for s2 in chess.scan_forward(sliders):
            new_targets = (b2.attacks(s2).mask & occ_enemy) & ~(board.attacks(s2).mask & board.occupied_co[enemy])
            for tsq in chess.scan_forward(new_targets):
                if chess.between(s2, tsq) & chess.BB_SQUARES[move.from_square]:
                    tp = b2.piece_at(tsq)
                    if tp is not None:
                        if tp.piece_type == chess.KING:
                            disc_found = "Discovered check"
                            break
                        if disc_found is None and PIECE_VAL[tp.piece_type] >= 300:
                            disc_found = "Discovered attack"
            if disc_found == "Discovered check":
                break
        if disc_found:
            tags.append(disc_found)
    except Exception:
        pass

    # --- Double check --------------------------------------------------------
    if gives_check and king_sq is not None:
        try:
            if b2.attackers(mover, king_sq).mask & chess.BB_SQUARES[move.to_square]:
                if b2.attackers(mover, king_sq).mask.bit_count() >= 2:
                    tags.append("Double check")
        except Exception:
            pass

    # --- Removing the defender ----------------------------------------------
    if is_capture and not board.is_en_passant(move):
        try:
            cap_piece = board.piece_at(move.to_square)
            if cap_piece is not None:
                # enemy pieces this captured piece used to defend
                def_after = {d["sq"] for d in loose_pieces_fast(b2, enemy)}
                for sq in chess.scan_forward(b2.occupied_co[enemy]):
                    if sq in def_after and sq != move.to_square:
                        if board.attackers(enemy, sq).mask & chess.BB_SQUARES[move.to_square]:
                            tags.append("Removing the defender")
                            break
        except Exception:
            pass

    # de-duplicate while keeping order
    seen = set()
    uniq = []
    for t in tags:
        if t not in seen:
            seen.add(t)
            uniq.append(t)
    return {"tags": uniq, "capture_gain": gain, "san": san, "checkmate": checkmate, "gives_check": gives_check}


# ----------------------------------------------------------------------------
# Error -> theme mapping
# ----------------------------------------------------------------------------
_REFUTE_THEME = [
    ("Back-rank mate", "Allowed back-rank mate"),
    ("Smothered mate", "Allowed smothered mate"),
    ("Checkmate", "Allowed checkmate"),
    ("Double check", "Allowed double check"),
    ("Fork", "Allowed fork"),
    ("Skewer", "Allowed skewer"),
    ("Pin", "Allowed pin"),
    ("Discovered check", "Allowed discovered check"),
    ("Discovered attack", "Allowed discovered attack"),
    ("Removing the defender", "Allowed defender removal"),
    ("Promotion", "Allowed promotion"),
    ("Sacrifice", "Allowed decisive sacrifice"),
    ("Hanging piece", "Left a piece hanging"),
    ("Winning capture", "Lost material"),
    ("Loose piece", "Lost material"),
]
_MISSED_THEME = [
    ("Back-rank mate", "Missed back-rank mate"),
    ("Smothered mate", "Missed smothered mate"),
    ("Checkmate", "Missed checkmate"),
    ("Double check", "Missed double check"),
    ("Fork", "Missed fork"),
    ("Skewer", "Missed skewer"),
    ("Pin", "Missed pin"),
    ("Discovered check", "Missed discovered check"),
    ("Discovered attack", "Missed discovered attack"),
    ("Removing the defender", "Missed defender removal"),
    ("Promotion", "Missed promotion"),
    ("Hanging piece", "Missed hanging piece"),
    ("Winning capture", "Missed winning capture"),
    ("Loose piece", "Missed loose piece"),
]


def _map_tags(tags: list[str], table: list[tuple[str, str]], limit: int = 2) -> list[str]:
    out = []
    for key, theme in table:
        if key in tags and theme not in out:
            out.append(theme)
            if len(out) >= limit:
                break
    return out


def themes_for_error(played_tags: list[str], refute_tags: list[str], best_tags: list[str],
                     *, missed_mate: bool, missed_win: bool, severity: str) -> list[str]:
    """Map an error's associated motifs into human-readable recurring themes."""
    themes: list[str] = []
    if missed_mate:
        themes.append("Missed mate")
    refute_mapped = _map_tags(refute_tags, _REFUTE_THEME, limit=2)
    if refute_mapped:
        themes.extend(refute_mapped)
    elif missed_win and not missed_mate:
        best_mapped = _map_tags(best_tags, _MISSED_THEME, limit=1)
        themes.extend(best_mapped or ["Missed win conversion"])
    elif best_tags:
        # No tactical refutation by the opponent, but the best move had a tactic.
        tactical = [t for t in best_tags if t in ("Fork", "Pin", "Skewer", "Checkmate", "Promotion", "Discovered attack", "Discovered check", "Hanging piece", "Winning capture", "Back-rank mate", "Smothered mate")]
        if tactical and severity in ("mistake", "blunder", "inaccuracy", "miss"):
            mapped = _map_tags(best_tags, _MISSED_THEME, limit=1)
            if mapped and mapped[0] not in ("Missed loose piece",):
                themes.extend(mapped)
    if not themes:
        if severity == "blunder":
            themes.append("Quiet blunder / miscalculation")
        elif severity == "mistake":
            themes.append("Positional or calculation mistake")
        elif severity == "inaccuracy":
            themes.append("Minor inaccuracy")
        else:
            themes.append("Missed win conversion")
    # If the only thing the opponent did was give check, name it as an attack.
    if themes in (["Allowed decisive sacrifice"],):
        pass
    out = []
    for t in themes:
        if t not in out:
            out.append(t)
    return out[:3]
