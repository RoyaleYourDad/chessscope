"""Live per-move analysis for local Human-vs-Human play.

This module reuses the single shared Stockfish handle + lock in
:mod:`chessprof.clone` (via ``clone._analyse``) so live analysis never spawns
a second persistent engine process. The engine lock is only held for the
actual search call; all motif detection and classification runs afterwards
without the lock, so concurrent requests stay safe.

Public entry point:
    analyze_move(fen, uci, depth=12, prev_error=False) -> dict
"""
from __future__ import annotations

from typing import Any

import chess

from . import clone, config, metrics, motifs
from .analysis import _terminal_position

DEFAULT_DEPTH = 12
MIN_DEPTH = 6
MAX_DEPTH = 18
MAX_PLIES = 10
BEFORE_MULTIPV = 2
AFTER_MULTIPV = 1
TERMINAL_CHECKMATE_CP = 12000


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------
def _clamp_depth(depth: Any) -> int:
    """Coerce *depth* to an int and clamp it to the supported range."""
    if isinstance(depth, bool) or depth is None:
        raise ValueError(f"depth must be an integer between {MIN_DEPTH} and {MAX_DEPTH}")
    try:
        d = int(depth)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"depth must be an integer between {MIN_DEPTH} and {MAX_DEPTH}") from exc
    return max(MIN_DEPTH, min(MAX_DEPTH, d))


def _parse_fen(fen: Any) -> chess.Board:
    if not isinstance(fen, str) or not fen.strip():
        raise ValueError("fen is required (FEN string of the position before the move)")
    try:
        return chess.Board(fen.strip())
    except Exception as exc:
        raise ValueError(f"Invalid FEN: {exc}") from exc


def _parse_move(board: chess.Board, uci: Any) -> chess.Move:
    if not isinstance(uci, str) or not uci.strip():
        raise ValueError("uci is required (move in coordinate notation, e.g. e2e4)")
    raw = uci.strip()
    try:
        move = chess.Move.from_uci(raw)
    except Exception as exc:
        raise ValueError(f"Invalid UCI move '{raw}': {exc}") from exc
    try:
        legal = move in board.legal_moves
    except Exception:
        legal = False
    if not legal:
        raise ValueError(f"Illegal move '{raw}' in the given position")
    return move


# ---------------------------------------------------------------------------
# Engine access (shared handle via clone._analyse)
# ---------------------------------------------------------------------------
def _engine_name() -> str | None:
    exe = config.find_engine()
    return exe.name if exe is not None else None


def _analyse_or_raise(board: chess.Board, depth: int, multipv: int) -> list[dict]:
    """Run the shared Stockfish handle; map any engine failure to RuntimeError."""
    try:
        infos = clone._analyse(board, depth, multipv)
    except FileNotFoundError as exc:
        raise RuntimeError(f"Stockfish is not available: {exc}") from exc
    except RuntimeError:
        raise
    except Exception as exc:  # engine crash / broken pipe / launch failure
        raise RuntimeError(f"Stockfish is not available: {exc}") from exc
    if not infos:
        raise RuntimeError("Stockfish is not available: engine returned no analysis lines")
    return infos


# ---------------------------------------------------------------------------
# Position dicts (shaped for chessprof.metrics)
# ---------------------------------------------------------------------------
def _pv_san_from(board: chess.Board, pv: list[str]) -> list[str]:
    """Convert a list of UCI moves into SAN from *board* (stops on illegal)."""
    out: list[str] = []
    b = board.copy(stack=False)
    for u in pv[:MAX_PLIES]:
        try:
            mv = chess.Move.from_uci(u)
            if mv not in b.legal_moves:
                break
            out.append(b.san(mv))
            b.push(mv)
        except Exception:
            break
    return out


def _terminal_position_dict(board: chess.Board) -> dict[str, Any]:
    """Position dict for a terminal board (checkmate / stalemate / draw)."""
    term = _terminal_position(board) or {}
    cp = int(term.get("cp") or 0)
    mate = term.get("mate")
    if mate is not None:
        mate = int(mate)
    return {
        "fen": board.fen(),
        "cp": cp,
        "mate": mate,
        "turn": "w" if board.turn == chess.WHITE else "b",
        "n_legal": 0,
        "depth": 0,
        "terminal": str(term.get("terminal") or "terminal"),
        "best_uci": None,
        "best_san": None,
        "lines": [],
        "second_gap_cp": None,
        "pv_san": [],
    }


def _build_position(board: chess.Board, infos: list[dict], depth: int) -> dict[str, Any]:
    """Build a White-POV position dict from ``clone._analyse`` infos."""
    turn = "w" if board.turn == chess.WHITE else "b"
    try:
        n_legal = int(board.legal_moves.count())
    except Exception:
        n_legal = 0

    lines: list[dict[str, Any]] = []
    max_depth = 0
    for info in infos:
        if not isinstance(info, dict):
            continue
        pv_objs = info.get("pv") or []
        score = info.get("score")
        if not pv_objs or score is None:
            continue
        try:
            cp, mate = clone._white_cp_mate(score)  # White POV
        except Exception:
            continue
        first = pv_objs[0]
        try:
            san = board.san(first)
        except Exception:
            try:
                san = first.uci()
            except Exception:
                continue
        try:
            pv_ucis = [mv.uci() for mv in pv_objs[:MAX_PLIES]]
        except Exception:
            continue
        lines.append({
            "move": first.uci(),
            "san": san,
            "cp": int(cp),
            "mate": int(mate) if mate is not None else None,
            "pv": pv_ucis,
            "pv_san": _pv_san_from(board, pv_ucis),
        })
        try:
            max_depth = max(max_depth, int(info.get("depth") or 0))
        except Exception:
            pass

    # White to move: highest White cp first. Black to move: lowest first.
    lines.sort(key=lambda ln: ln["cp"], reverse=(turn == "w"))
    best = lines[0] if lines else None
    second_gap = int(abs(lines[0]["cp"] - lines[1]["cp"])) if len(lines) >= 2 else None
    return {
        "fen": board.fen(),
        "cp": int(best["cp"]) if best else 0,
        "mate": best["mate"] if best else None,
        "turn": turn,
        "n_legal": n_legal,
        "depth": int(max_depth or depth),
        "terminal": None,
        "best_uci": best["move"] if best else None,
        "best_san": best["san"] if best else None,
        "lines": lines,
        "second_gap_cp": second_gap,
        "pv_san": list(best["pv_san"]) if best else [],
    }


# ---------------------------------------------------------------------------
# Motif analysis (best-effort, never fatal)
# ---------------------------------------------------------------------------
def _is_retreat(board: chess.Board, move: chess.Move) -> bool:
    try:
        if board.turn == chess.WHITE:
            return chess.square_rank(move.to_square) < chess.square_rank(move.from_square)
        return chess.square_rank(move.to_square) > chess.square_rank(move.from_square)
    except Exception:
        return False


def _already_lost_piece(board: chess.Board, move: chess.Move) -> bool:
    """True when the moved piece was already attacked by a cheaper enemy piece."""
    try:
        piece = board.piece_at(move.from_square)
        if piece is None:
            return False
        val = motifs.PIECE_VAL.get(piece.piece_type, 0)
        for sq in chess.scan_forward(board.attackers(not board.turn, move.from_square).mask):
            attacker = board.piece_at(sq)
            if attacker is not None and motifs.PIECE_VAL.get(attacker.piece_type, 0) < val:
                return True
    except Exception:
        return False
    return False


def _motif_context(
    before: chess.Board,
    move: chess.Move,
    ev: dict,
    before_pos: dict,
    after_pos: dict,
) -> dict[str, Any]:
    """Best-effort sacrifice/tag detection, mirroring analysis.analyze_game.

    Returns played_tags, best_tags, sacrifice, piece_sacrifice. Any motif error
    falls back to neutral values so a live request never crashes on tactics.
    """
    played_tags: list[str] = []
    best_tags: list[str] = []
    sacrifice = False
    piece_sacrifice = False
    try:
        played_desc = motifs.describe_move(before, move)
        played_tags = [str(t) for t in (played_desc.get("tags") or [])]

        pv_line = [move.uci()] + list(after_pos["lines"][0].get("pv") or []) if after_pos.get("lines") else [move.uci()]
        sac_deltas = motifs.pv_material_profile(before, pv_line, before.turn, max_plies=8)
        sacrifice = bool(motifs.is_sacrifice_profile(sac_deltas, threshold=-180))
        if sacrifice and "Sacrifice" not in played_tags:
            played_tags.append("Sacrifice")

        best_move: chess.Move | None = None
        if ev.get("best_uci"):
            try:
                best_move = chess.Move.from_uci(ev["best_uci"])
            except Exception:
                best_move = None

        best_desc = played_desc
        if best_move is not None and not ev.get("played_is_best"):
            best_desc = motifs.describe_move(before, best_move)
        best_tags = [str(t) for t in (best_desc.get("tags") or [])]

        if best_move is not None and not ev.get("played_is_best"):
            bgain = best_desc.get("capture_gain")
            breply_gain = 0
            best_pv = before_pos["lines"][0].get("pv") if before_pos.get("lines") else []
            if best_pv and len(best_pv) >= 2:
                try:
                    btmp = before.copy(stack=False)
                    btmp.push(best_move)
                    breply_gain = motifs.reply_material_gain(btmp, best_pv[1])
                except Exception:
                    breply_gain = 0
            if ((bgain is not None and bgain <= -150) or breply_gain >= 180) and "Sacrifice" not in best_tags:
                best_tags.append("Sacrifice")

        sac_piece = before.piece_at(move.from_square)
        already_lost = _already_lost_piece(before, move)
        piece_sacrifice = bool(
            sacrifice
            and not already_lost
            and (
                (sac_piece is not None and sac_piece.piece_type != chess.PAWN)
                or (min(sac_deltas) if sac_deltas else 0) <= -250
            )
        )
    except Exception:
        played_tags = []
        best_tags = []
        sacrifice = False
        piece_sacrifice = False
    return {
        "played_tags": played_tags,
        "best_tags": best_tags,
        "sacrifice": sacrifice,
        "piece_sacrifice": piece_sacrifice,
    }


def _error_themes(
    before: chess.Board,
    after: chess.Board,
    played_tags: list[str],
    best_tags: list[str],
    refute_uci: str | None,
    cls: dict,
    is_error_move: bool,
) -> list[str]:
    if not is_error_move:
        return []
    refute_tags: list[str] = []
    if refute_uci:
        try:
            rm = chess.Move.from_uci(refute_uci)
            if rm in after.legal_moves:
                refute_tags = [str(t) for t in (motifs.describe_move(after, rm).get("tags") or [])]
        except Exception:
            refute_tags = []
    try:
        themes = motifs.themes_for_error(
            played_tags, refute_tags, best_tags,
            missed_mate=bool(cls.get("missed_mate")),
            missed_win=bool(cls.get("missed_win")),
            severity=str(cls.get("severity") or ""),
        )
        return [str(t) for t in themes]
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def analyze_move(fen: str, uci: str, depth: int = DEFAULT_DEPTH, prev_error: bool = False) -> dict[str, Any]:
    """Analyse a single legal move live (before -> after) with Stockfish.

    Args:
        fen: FEN of the position *before* the move.
        uci: Move to analyse in UCI coordinate notation (must be legal).
        depth: Engine depth, clamped to ``MIN_DEPTH..MAX_DEPTH``.
        prev_error: True when the opponent's previous move was a mistake/blunder
                    (enables missed-win detection in ``metrics.classify``).

    Raises:
        ValueError: invalid FEN, invalid/illegal UCI move or bad depth.
        RuntimeError: Stockfish is missing or failed to analyse.
    """
    board = _parse_fen(fen)
    move = _parse_move(board, uci)
    d = _clamp_depth(depth)

    exe = config.find_engine()
    if exe is None or not exe.exists():
        raise RuntimeError(
            "Stockfish is not available: no engine executable found under engine/. "
            "Launch ChessScope once to download Stockfish or place stockfish*.exe in engine/."
        )

    before = board.copy()
    color = "white" if before.turn == chess.WHITE else "black"
    move_num = int(before.fullmove_number)
    played_uci = move.uci()
    san = before.san(move)
    after = before.copy()
    after.push(move)

    before_infos = _analyse_or_raise(before, d, BEFORE_MULTIPV)
    before_pos = _build_position(before, before_infos, d)

    outcome = after.outcome(claim_draw=False)
    if outcome is None:
        after_pos = _build_position(after, _analyse_or_raise(after, d, AFTER_MULTIPV), d)
        status_after = "playing"
        winner: str | None = None
    else:
        after_pos = _terminal_position_dict(after)
        if outcome.winner is True:
            status_after, winner = "checkmate", "white"
        elif outcome.winner is False:
            status_after, winner = "checkmate", "black"
        elif after.is_stalemate():
            status_after, winner = "stalemate", None
        else:
            status_after, winner = "draw", None

    # Classification: pure math + best-effort motifs, all outside the engine lock.
    ev = metrics.move_eval(before_pos, after_pos, color, played_uci)
    is_retreat = _is_retreat(before, move)
    motif = _motif_context(before, move, ev, before_pos, after_pos)
    played_tags = motif["played_tags"]
    best_tags = motif["best_tags"]
    sacrifice = motif["sacrifice"]
    piece_sacrifice = motif["piece_sacrifice"] if sacrifice else False

    cls = metrics.classify(
        ev, before_pos,
        sacrifice=sacrifice,
        rating=None,
        prev_opp_error=bool(prev_error),
        played_tags=played_tags,
        best_tags=best_tags,
        piece_sacrifice=piece_sacrifice,
        is_retreat=is_retreat,
        is_recapture=False,
    )

    after_best = after_pos["lines"][0] if after_pos.get("lines") else None
    refute_uci = after_best["move"] if after_best else None
    refute_san = after_best["san"] if after_best else None
    refute_pv_san = list(after_best.get("pv_san") or []) if after_best else []

    is_error_move = (
        cls["severity"] in ("inaccuracy", "mistake", "blunder")
        or cls["missed_win"]
        or cls["missed_mate"]
    )
    themes = _error_themes(before, after, played_tags, best_tags, refute_uci, cls, is_error_move)

    after_cp = int(after_pos["cp"])
    after_mate = after_pos["mate"]

    return {
        "ok": True,
        "fen_before": before.fen(),
        "fen_after": after.fen(),
        "uci": played_uci,
        "san": san,
        "color": color,
        "move_num": move_num,
        "before": before_pos,
        "after": after_pos,
        "eval": {
            "cp": after_cp,
            "mate": after_mate,
            "win_white": float(metrics.winprob_white(after_pos)),
            "text": metrics.format_eval(after_cp, after_mate),
        },
        "move": {
            "label": cls["label"],
            "severity": cls["severity"],
            "acc": ev["acc"],
            "delta_win": ev["delta_win"],
            "cp_loss": ev["cp_loss_capped"],
            "win_before": ev["win_before"],
            "win_after": ev["win_after"],
            "best_uci": ev["best_uci"],
            "best_san": ev["best_san"],
            "played_is_best": ev["played_is_best"],
            "only_move": ev["only_move"],
            "missed_mate": cls["missed_mate"],
            "missed_win": cls["missed_win"],
            "brilliant": cls["brilliant"],
            "great": cls["great"],
            "tricky": cls["tricky"],
            "sacrifice": cls["sacrifice"],
            "tags": played_tags,
            "refute_uci": refute_uci,
            "refute_san": refute_san,
            "refute_pv_san": refute_pv_san,
            "themes": themes,
        },
        "status_after": status_after,
        "winner": winner,
        "depth": d,
        "engine": _engine_name(),
    }
