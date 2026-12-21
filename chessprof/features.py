"""Board-state features computed for the profiled player's moves.

These feed the positional, king-safety, time-management and playstyle parts of
the profile. Everything is derived from python-chess boards so it is fully
offline and deterministic.
"""
from __future__ import annotations

from .motifs import PIECE_NAME, PIECE_VAL, loose_pieces_fast

import chess

CENTER = [chess.D4, chess.E4, chess.D5, chess.E5]
CENTER_MASK = 0
for _sq in CENTER:
    CENTER_MASK |= chess.BB_SQUARES[_sq]
EXT_CENTER = [
    chess.C3, chess.D3, chess.E3, chess.F3, chess.C4, chess.F4, chess.C5, chess.F5,
    chess.C6, chess.D6, chess.E6, chess.F6,
]
EXT_CENTER_MASK = 0
for _sq in EXT_CENTER:
    EXT_CENTER_MASK |= chess.BB_SQUARES[_sq]

HOME_MINORS = {
    chess.WHITE: [chess.B1, chess.G1, chess.C1, chess.F1],
    chess.BLACK: [chess.B8, chess.G8, chess.C8, chess.F8],
}
HOME_KING = {chess.WHITE: chess.E1, chess.BLACK: chess.E8}


def _bitcount(bb: int) -> int:
    return bin(bb).count("1")


def _has_pawn(board: chess.Board, color: bool, file: int) -> bool:
    if file < 0 or file > 7:
        return False
    for r in range(8):
        p = board.piece_at(chess.square(file, r))
        if p is not None and p.color == color and p.piece_type == chess.PAWN:
            return True
    return False


def nonpawn_material_units(board: chess.Board) -> float:
    """Total non-pawn, non-king material in pawn units (start position = 62)."""
    total = 0.0
    vals = {chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
    for pt, v in vals.items():
        total += _bitcount(board.pieces(pt, chess.WHITE).mask | board.pieces(pt, chess.BLACK).mask) * v
    return total


def phase_of(board: chess.Board) -> str:
    mat = nonpawn_material_units(board)
    queens = _bitcount(board.queens)
    fullmove = board.fullmove_number
    if mat <= 24:
        return "endgame"
    if queens == 0 and mat <= 44:
        return "endgame"
    if fullmove <= 10 and mat >= 46:
        return "opening"
    return "middlegame"


def pawn_structure(board: chess.Board, color: bool) -> dict:
    enemy = not color
    pawns = board.pawns & board.occupied_co[color]
    sqs = list(chess.scan_forward(pawns))
    files = [0] * 8
    for sq in sqs:
        files[chess.square_file(sq)] += 1
    doubled = sum(max(0, c - 1) for c in files)
    islands = sum(1 for f in range(8) if files[f] > 0 and (f == 0 or files[f - 1] == 0))
    epawns = [(chess.square_file(s), chess.square_rank(s)) for s in chess.scan_forward(board.pawns & board.occupied_co[enemy])]
    isolated = 0
    passed = 0
    connected = 0
    advanced = 0
    center_pawns = 0
    for sq in sqs:
        f, r = chess.square_file(sq), chess.square_rank(sq)
        left = files[f - 1] if f > 0 else 0
        right = files[f + 1] if f < 7 else 0
        if left == 0 and right == 0:
            isolated += 1
        # passed pawn: no enemy pawn on same/adjacent file ahead
        is_passed = True
        for ef, er in epawns:
            if abs(ef - f) <= 1:
                if (color == chess.WHITE and er > r) or (color == chess.BLACK and er < r):
                    is_passed = False
                    break
        if is_passed:
            passed += 1
        # connected: own pawn on adjacent file one rank away
        if left or right:
            for ef in (f - 1, f + 1):
                if 0 <= ef <= 7 and files[ef] > 0:
                    for dr in (-1, 0, 1):
                        rr = r + dr
                        if 0 <= rr <= 7:
                            p = board.piece_at(chess.square(ef, rr))
                            if p is not None and p.color == color and p.piece_type == chess.PAWN:
                                connected += 1
                                break
                    else:
                        continue
                    break
        if (color == chess.WHITE and r >= 4) or (color == chess.BLACK and r <= 3):
            advanced += 1
        if f in (3, 4) and ((color == chess.WHITE and r >= 3) or (color == chess.BLACK and r <= 4)):
            center_pawns += 1
    return {
        "doubled": doubled, "isolated": isolated, "passed": passed, "islands": islands,
        "connected": connected, "advanced": advanced, "center_pawns": center_pawns,
    }


def king_safety(board: chess.Board, color: bool) -> dict:
    enemy = not color
    ksq = board.king(color)
    if ksq is None:
        return {"shield": 0, "open_near": 0, "zone_attacks": 0, "king_rank": 0, "king_file": 0}
    kf, kr = chess.square_file(ksq), chess.square_rank(ksq)
    fwd = 1 if color == chess.WHITE else -1
    shield = 0
    for f in range(max(0, kf - 1), min(7, kf + 1) + 1):
        for step in (1, 2):
            rr = kr + fwd * step
            if 0 <= rr <= 7:
                p = board.piece_at(chess.square(f, rr))
                if p is not None and p.color == color and p.piece_type == chess.PAWN:
                    shield += 1
    open_near = 0
    semi_near = 0
    for f in range(max(0, kf - 1), min(7, kf + 1) + 1):
        if not _has_pawn(board, color, f):
            open_near += 1
        if not _has_pawn(board, enemy, f):
            semi_near += 1
    zone = chess.BB_KING_ATTACKS[ksq] | chess.BB_SQUARES[ksq]
    union = 0
    for s in chess.scan_forward(board.occupied_co[enemy]):
        union |= board.attacks(s).mask
    zone_attacks = _bitcount(union & zone)
    return {
        "shield": shield, "open_near": open_near, "semi_open_near": semi_near,
        "zone_attacks": zone_attacks, "king_rank": kr, "king_file": kf,
        "back_rank": (kr == 0 if color == chess.WHITE else kr == 7),
    }


def piece_activity(board: chess.Board, color: bool) -> dict:
    enemy = not color
    own_occ = board.occupied_co[color]
    union = 0
    mobility = 0
    for sq in chess.scan_forward(own_occ):
        p = board.piece_at(sq)
        if p is None or p.piece_type == chess.KING:
            continue
        a = board.attacks(sq).mask
        union |= a
        mobility += _bitcount(a)
    center = _bitcount(union & CENTER_MASK) + _bitcount(union & EXT_CENTER_MASK)
    space_mask = chess.BB_RANKS[4] | chess.BB_RANKS[5] | chess.BB_RANKS[6] | chess.BB_RANKS[7] if color == chess.WHITE else (
        chess.BB_RANKS[0] | chess.BB_RANKS[1] | chess.BB_RANKS[2] | chess.BB_RANKS[3]
    )
    space = _bitcount(union & space_mask & ~own_occ)
    minors = board.pieces(chess.KNIGHT, color).mask | board.pieces(chess.BISHOP, color).mask
    home_m = 0
    for sq in HOME_MINORS[color]:
        p = board.piece_at(sq)
        if p is not None and p.color == color and p.piece_type in (chess.KNIGHT, chess.BISHOP):
            home_m += 1
    developed = max(0, _bitcount(minors) - home_m)
    bishop_pair = _bitcount(board.pieces(chess.BISHOP, color).mask) >= 2
    rooks_open = 0
    for sq in chess.scan_forward(board.pieces(chess.ROOK, color).mask):
        f = chess.square_file(sq)
        if not _has_pawn(board, color, f):
            rooks_open += 1
    outposts = 0
    for sq in chess.scan_forward(board.pieces(chess.KNIGHT, color).mask):
        f, r = chess.square_file(sq), chess.square_rank(sq)
        if f in (0, 7):
            continue
        rel = r if color == chess.WHITE else 7 - r
        if 3 <= rel <= 5:
            # defended by own pawn and not attackable by an enemy pawn
            own_pawn_def = False
            for pf in (f - 1, f + 1):
                pr = r - 1 if color == chess.WHITE else r + 1
                if 0 <= pf <= 7 and 0 <= pr <= 7:
                    p = board.piece_at(chess.square(pf, pr))
                    if p is not None and p.color == color and p.piece_type == chess.PAWN:
                        own_pawn_def = True
                        break
            enemy_pawn_attack = False
            for ef in (f - 1, f + 1):
                er = r + 1 if color == chess.WHITE else r - 1
                if 0 <= ef <= 7 and 0 <= er <= 7:
                    p = board.piece_at(chess.square(ef, er))
                    if p is not None and p.color == enemy and p.piece_type == chess.PAWN:
                        enemy_pawn_attack = True
                        break
            if own_pawn_def and not enemy_pawn_attack:
                outposts += 1
    queen = board.pieces(chess.QUEEN, color).mask
    queen_home = bool(queen & chess.BB_SQUARES[chess.D1 if color == chess.WHITE else chess.D8])
    return {
        "mobility": mobility, "center": center, "space": space, "developed_minors": developed,
        "home_minors": home_m, "minors": _bitcount(minors), "bishop_pair": bishop_pair,
        "rooks_open": rooks_open, "outposts": outposts, "queen_home": queen_home,
    }



def endgame_type(board: chess.Board) -> str:
    """Coarse endgame category from the present material."""
    queens = _bitcount(board.queens)
    rooks = _bitcount(board.rooks)
    minors = _bitcount(board.knights | board.bishops)
    if queens:
        return "Queen endgame"
    if rooks and minors:
        return "Rook + minor piece"
    if rooks:
        return "Rook endgame"
    if minors:
        return "Minor piece endgame"
    return "Pawn endgame"

def material_values(board: chess.Board) -> tuple[int, int]:
    """(white, black) material in centipawns, excluding kings."""
    w = b = 0
    for pt, v in PIECE_VAL.items():
        if pt == chess.KING:
            continue
        w += _bitcount(board.pieces(pt, chess.WHITE).mask) * v
        b += _bitcount(board.pieces(pt, chess.BLACK).mask) * v
    return w, b


def compute_features(
    board: chess.Board,
    move: chess.Move,
    *,
    user_color: str,
    ply: int,
    state: dict,
    clock: float | None = None,
    spent: float | None = None,
    base_seconds: float | None = None,
    inc_seconds: float = 0.0,
) -> dict:
    """Features of the user's position before playing `move` plus the move's nature."""
    uc = chess.WHITE if user_color == "white" else chess.BLACK
    oc = not uc
    wmat, bmat = material_values(board)
    umat, omat = (wmat, bmat) if uc == chess.WHITE else (bmat, wmat)
    phase = phase_of(board)
    ps = pawn_structure(board, uc)
    ks = king_safety(board, uc)
    act = piece_activity(board, uc)
    oact = piece_activity(board, oc)
    loose_u = loose_pieces_fast(board, uc)
    loose_o = loose_pieces_fast(board, oc)
    rights_mask = (chess.BB_A1 | chess.BB_H1) if uc == chess.WHITE else (chess.BB_A8 | chess.BB_H8)
    castling_rights = _bitcount(board.castling_rights & rights_mask)
    piece = board.piece_at(move.from_square)
    ptype = piece.piece_type if piece else None
    cap_piece = board.piece_at(move.to_square) if board.is_capture(move) else None
    try:
        gives_check = board.gives_check(move)
    except Exception:
        gives_check = False
    clock_frac = None
    time_trouble = False
    if clock is not None and base_seconds:
        clock_frac = round(clock / base_seconds, 4)
        time_trouble = clock <= max(8.0, 0.08 * base_seconds)
    move_number = board.fullmove_number
    return {
        "phase": phase,
        "endgame_type": endgame_type(board) if phase == "endgame" else None,
        "move_number": move_number,
        "user_material": umat // 100,
        "opp_material": omat // 100,
        "material_diff": (umat - omat) // 100,
        "queens": _bitcount(board.queens),
        "nonpawn_units": int(nonpawn_material_units(board)),
        # pawns
        "doubled": ps["doubled"], "isolated": ps["isolated"], "passed": ps["passed"],
        "islands": ps["islands"], "connected": ps["connected"], "advanced_pawns": ps["advanced"],
        "center_pawns": ps["center_pawns"],
        # king
        "king_shield": ks["shield"], "king_open_near": ks["open_near"],
        "king_zone_attacks": ks["zone_attacks"], "castled": bool(state.get("castled")),
        "castled_move": state.get("castled_move"),
        "king_moved": bool(state.get("king_moved")),
        "castling_rights": castling_rights,
        "king_back_rank": ks["back_rank"],
        # activity
        "mobility": act["mobility"], "opp_mobility": oact["mobility"],
        "center": act["center"], "opp_center": oact["center"], "space": act["space"],
        "developed_minors": act["developed_minors"], "minor_pieces": act["minors"],
        "bishop_pair": act["bishop_pair"], "rooks_open": act["rooks_open"],
        "outposts": act["outposts"], "queen_home": act["queen_home"],
        # loose pieces
        "loose_count": len(loose_u),
        "loose_value": sum(x["value"] for x in loose_u),
        "loose_undefended": sum(1 for x in loose_u if not x["defended"]),
        "opp_loose_count": len(loose_o),
        "opp_loose_value": sum(x["value"] for x in loose_o),
        "opp_loose_undefended": sum(1 for x in loose_o if not x["defended"]),
        # move nature
        "is_capture": bool(board.is_capture(move)),
        "is_check": bool(gives_check),
        "is_castle": bool(board.is_castling(move)),
        "is_promo": bool(move.promotion),
        "is_pawn_move": ptype == chess.PAWN,
        "is_queen_move": ptype == chess.QUEEN,
        "is_king_move": ptype == chess.KING,
        "is_minor_move": ptype in (chess.KNIGHT, chess.BISHOP),
        "is_rook_move": ptype == chess.ROOK,
        "moved_piece": PIECE_NAME.get(ptype, ""),
        "captured_piece": PIECE_NAME.get(cap_piece.piece_type, "") if cap_piece else "",
        "en_passant": bool(board.is_en_passant(move)),
        # clock / time
        "clock": round(clock, 1) if clock is not None else None,
        "spent": round(spent, 1) if spent is not None else None,
        "base_seconds": base_seconds,
        "increment_seconds": inc_seconds,
        "clock_frac": clock_frac,
        "time_trouble": time_trouble,
        # opening context
        "early_queen": bool(state.get("early_queen")),
        "ply": ply,
    }
