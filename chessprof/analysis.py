"""Stockfish game analysis: two-pass deep evaluation, motifs and features.

Pass 1 evaluates every position at base depth (MultiPV 2). Pass 2 detects
suspicious / decisive / sharp positions from pass 1 and re-evaluates them (and
their successors) at critical depth with more lines. All per-game results are
cached on disk and keyed by an analysis signature so runs are resumable.
"""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path

import chess
import chess.engine

from . import config, metrics, motifs
from .features import compute_features, phase_of


class AnalysisCancelled(Exception):
    """Raised when a caller asks an in-progress game analysis to stop."""


# ----------------------------------------------------------------------------
# Worker-local engine handle
# ----------------------------------------------------------------------------
_ENGINE: chess.engine.SimpleEngine | None = None
_ENGINE_PATH: str | None = None
_ENGINE_HASH: int = 64


def _worker_init(engine_path: str, hash_mb: int) -> None:
    global _ENGINE, _ENGINE_PATH, _ENGINE_HASH
    _ENGINE_PATH = engine_path
    _ENGINE_HASH = hash_mb
    _ENGINE = chess.engine.SimpleEngine.popen_uci(engine_path)
    _ENGINE.configure({"Threads": 1, "Hash": int(hash_mb)})
    atexit.register(_quit_engine)


def _quit_engine() -> None:
    global _ENGINE
    try:
        if _ENGINE is not None:
            _ENGINE.quit()
    except Exception:
        pass
    _ENGINE = None


def _restart_engine() -> None:
    global _ENGINE
    try:
        if _ENGINE is not None:
            _ENGINE.quit()
    except Exception:
        pass
    try:
        if _ENGINE_PATH:
            _ENGINE = chess.engine.SimpleEngine.popen_uci(_ENGINE_PATH)
            _ENGINE.configure({"Threads": 1, "Hash": int(_ENGINE_HASH)})
        else:
            _ENGINE = None
    except Exception:
        _ENGINE = None


# ----------------------------------------------------------------------------
# Signatures / cache paths
# ----------------------------------------------------------------------------
CLS_VERSION = "ep-v3"


def preset_sig(preset_name: str) -> str:
    p = config.PRESETS[preset_name]
    raw = "|".join(str(x) for x in (
        config.VERSION, preset_name, p["base_depth"], p["critical_depth"],
        p["base_multipv"], p["critical_multipv"], p["crit_threshold"], "analysis-v6-ep",
    ))
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def analysis_dir(username: str) -> Path:
    from .fetch import _slug
    return config.ANALYSIS_DIR / _slug(username)


def analysis_path(username: str, game_id: str) -> Path:
    return analysis_dir(username) / f"{game_id}.json"


def _valid_sigs() -> set[str]:
    return {preset_sig(name) for name in config.PRESETS}


def load_analysis(username: str, game_id: str) -> dict | None:
    p = analysis_path(username, game_id)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or not data.get("plies") or not data.get("positions"):
        return None
    if data.get("cls") != CLS_VERSION:
        try:
            data = _reclassify(data, username)
            p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    return data


def load_all_analyses(username: str) -> dict[str, dict]:
    d = analysis_dir(username)
    out: dict[str, dict] = {}
    if not d.exists():
        return out
    valid = _valid_sigs()
    for p in d.glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("game_id") and data.get("plies") and data.get("positions"):
                if data.get("cls") != CLS_VERSION:
                    try:
                        data = _reclassify(data, username)
                        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                    except Exception:
                        pass
                out[data["game_id"]] = data

        except Exception:
            continue
    return out


# ----------------------------------------------------------------------------
# Engine position evaluation
# ----------------------------------------------------------------------------
def _terminal_position(board: chess.Board) -> dict | None:
    try:
        outcome = board.outcome(claim_draw=False)
    except Exception:
        outcome = None
    if outcome is None:
        return None
    if outcome.winner is True:
        cp, mate = 12000, 0  # White delivered checkmate
    elif outcome.winner is False:
        cp, mate = -12000, 0  # Black delivered checkmate
    else:
        cp, mate = 0, None
    term = outcome.termination.name.lower() if outcome.termination is not None else "terminal"
    return {
        "cp": cp, "mate": mate, "lines": [], "depth": 0, "deep": False,
        "terminal": term, "turn": "w" if board.turn == chess.WHITE else "b",
        "n_legal": 0, "best_san": None, "second_gap_cp": None,
    }


def _score_to_cp_mate(white_score) -> tuple[int, int | None]:
    """Convert a PovScore.white() Score into White-POV (cp, mate)."""
    if white_score.is_mate():
        m = int(white_score.mate())
        if m == 0:
            return (0, 0)
        cp = (12000 - 100 * min(abs(m), 60)) * (1 if m > 0 else -1)
        return (int(cp), int(m))
    cp = int(white_score.score())
    cp = max(-12000, min(12000, cp))
    return (cp, None)


def eval_position(engine: chess.engine.SimpleEngine, board: chess.Board, depth: int, multipv: int, deep: bool) -> dict:
    term = _terminal_position(board)
    if term is not None:
        term["deep"] = deep
        return term
    turn = "w" if board.turn == chess.WHITE else "b"
    n_legal = board.legal_moves.count()
    try:
        raw = engine.analyse(board, chess.engine.Limit(depth=int(depth)), multipv=int(multipv))
    except Exception:
        _restart_engine()
        raw = engine.analyse(board, chess.engine.Limit(depth=int(depth)), multipv=int(multipv))
    infos = raw if isinstance(raw, list) else [raw]
    lines = []
    max_depth = 0
    for info in infos:
        if not isinstance(info, dict):
            continue
        pv = info.get("pv") or []
        score = info.get("score")
        if not pv or score is None:
            continue
        try:
            sw = score.white()
            cp, mate = _score_to_cp_mate(sw)
        except Exception:
            continue
        lines.append({
            "move": pv[0].uci(),
            "cp": cp, "mate": mate,
            "pv": [m.uci() for m in pv[:10]],
        })
        try:
            max_depth = max(max_depth, int(info.get("depth") or 0))
        except Exception:
            pass
    # Best line first from the side-to-move's point of view. `cp` is stored
    # from White's POV, so for Black to move the best line has the LOWEST cp.
    if turn == "w":
        lines.sort(key=lambda ln: ln["cp"], reverse=True)
    else:
        lines.sort(key=lambda ln: ln["cp"])
    best_san = None
    second_gap = None
    if lines:
        try:
            best_san = board.san(chess.Move.from_uci(lines[0]["move"]))
        except Exception:
            best_san = None
        if len(lines) >= 2:
            second_gap = int(abs(lines[0]["cp"] - lines[1]["cp"]))
    return {
        "cp": lines[0]["cp"] if lines else 0,
        "mate": lines[0]["mate"] if lines else None,
        "lines": lines,
        "depth": max_depth or int(depth),
        "deep": bool(deep),
        "terminal": None,
        "turn": turn,
        "n_legal": int(n_legal),
        "best_san": best_san,
        "second_gap_cp": second_gap,
    }


# ----------------------------------------------------------------------------
# Core per-game analysis
# ----------------------------------------------------------------------------
def _public_position(pos: dict, i: int, fen: str) -> dict:
    return {
        "i": i, "fen": fen, "cp": pos["cp"], "mate": pos.get("mate"),
        "lines": [{"move": ln["move"], "cp": ln["cp"], "mate": ln.get("mate"), "pv": ln["pv"]} for ln in pos.get("lines", [])],
        "depth": pos.get("depth", 0), "deep": bool(pos.get("deep")), "terminal": pos.get("terminal"),
    }


def analyze_game(
    engine: chess.engine.SimpleEngine,
    game: dict,
    preset_name: str,
    *,
    progress=None,
    should_stop=None,
) -> dict:
    t0 = time.time()
    preset = config.PRESETS[preset_name]
    sig = preset_sig(preset_name)

    def tick(stage: str, done: int, total: int, **extra) -> None:
        if progress:
            try:
                progress(stage, done, total, **extra)
            except Exception:
                pass

    def check_stop() -> None:
        if should_stop and should_stop():
            raise AnalysisCancelled()
    username = game["username"]
    user_color = game["user_color"]
    base_sec = game.get("base_seconds")
    inc = float(game.get("increment_seconds") or 0.0)
    if base_sec is not None:
        base_sec = float(base_sec)

    try:
        move_objs = [chess.Move.from_uci(m["uci"]) for m in game["moves"]]
    except Exception as e:
        raise RuntimeError(f"Bad move list: {e}")
    n = len(move_objs)
    boards: list[chess.Board] = [chess.Board(game.get("start_fen") or chess.STARTING_FEN)]
    for mv in move_objs:
        b = boards[-1].copy(stack=False)
        try:
            b.push(mv)
        except Exception as e:
            raise RuntimeError(f"Illegal move {mv.uci()} at ply {len(boards)}: {e}")
        boards.append(b)
    fens = [b.fen() for b in boards]

    # ---------------- Pass 1: base evaluation of every position ------------
    positions: list[dict] = []
    total_positions = n + 1
    tick("pass1", 0, total_positions, total_positions=total_positions, plies=n)
    for i in range(total_positions):
        check_stop()
        positions.append(eval_position(engine, boards[i], preset["base_depth"], preset["base_multipv"], deep=False))
        tick("pass1", i + 1, total_positions, total_positions=total_positions, plies=n)

    # ---------------- Pass 2: pick critical positions for deep re-check -----
    critical: set[int] = set()
    crit_thr = float(preset["crit_threshold"])
    single_pass = bool(preset.get("single_pass"))
    for i in range(n):
        b = boards[i]
        mover = "white" if b.turn == chess.WHITE else "black"
        wb = metrics.winprob_mover(positions[i], mover, rating=(game.get("user_rating") if mover == user_color else game.get("opp_rating")))
        wa = metrics.winprob_mover(positions[i + 1], mover, rating=(game.get("user_rating") if mover == user_color else game.get("opp_rating")))
        drop = wb - wa
        played = move_objs[i].uci()
        pos_i = positions[i]
        best = pos_i["lines"][0]["move"] if pos_i.get("lines") else None
        n_legal = pos_i.get("n_legal") or 0
        gap = pos_i.get("second_gap_cp")
        suspect = drop >= crit_thr
        # Candidate brilliancy / only-move: best move with a big gap or forced.
        sharp_best = played == best and gap is not None and gap >= 120 and 8.0 <= wb <= 92.0
        # Immediate material concession (possible sacrifice): needs a deep PV.
        mat_before = motifs.material(b, b.turn)
        mat_after = motifs.material(boards[i + 1], b.turn)
        sac_candidate = (mat_after - mat_before) <= -150
        if not single_pass and (suspect or sharp_best or sac_candidate):
            critical.add(i)
            critical.add(i + 1)
    critical_order = sorted(critical)
    total_critical = len(critical_order)
    tick("pass2", 0, total_critical, total_positions=total_positions, plies=n, deep_total=total_critical)
    for j, i in enumerate(critical_order):
        check_stop()
        if not positions[i].get("terminal"):
            positions[i] = eval_position(engine, boards[i], preset["critical_depth"], preset["critical_multipv"], deep=True)
        tick("pass2", j + 1, total_critical, total_positions=total_positions, plies=n, deep_total=total_critical)

    # ---------------- Build plies -------------------------------------------
    tick("building", 0, n, total_positions=total_positions, plies=n, deep_total=total_critical)
    plies: list[dict] = []
    state = {
        chess.WHITE: {"castled": False, "castled_move": None, "king_moved": False, "early_queen": False},
        chess.BLACK: {"castled": False, "castled_move": None, "king_moved": False, "early_queen": False},
    }
    prev_clock = {chess.WHITE: base_sec, chess.BLACK: base_sec}

    for i, mv in enumerate(move_objs):
        b = boards[i]
        b_after = boards[i + 1]
        mover_bool = b.turn
        mover = "white" if mover_bool == chess.WHITE else "black"
        played = mv.uci()
        pos_b, pos_a = positions[i], positions[i + 1]
        mrec = game["moves"][i]
        san = mrec.get("san") or played
        phase = phase_of(b)

        mover_rating = game.get("user_rating") if mover == user_color else game.get("opp_rating")
        ev = metrics.move_eval(pos_b, pos_a, mover, played, rating=mover_rating)

        # Sacrifice detection (local + engine-PV based):
        #  * the played capture itself loses material by SEE, or
        #  * the opponent's best reply simply wins material from us.
        reply_uci = pos_a["lines"][0]["move"] if pos_a.get("lines") else None
        reply_gain = motifs.reply_material_gain(b_after, reply_uci)
        played_desc = motifs.describe_move(b, mv)
        gain = played_desc.get("capture_gain")
        _pv_line = [mv.uci()] + (pos_a["lines"][0]["pv"] if pos_a.get("lines") else [])
        _sac_deltas = motifs.pv_material_profile(b, _pv_line, b.turn, max_plies=8)
        sacrifice = motifs.is_sacrifice_profile(_sac_deltas, threshold=-180)
        if sacrifice and "Sacrifice" not in played_desc["tags"]:
            played_desc["tags"].append("Sacrifice")


        best_desc = played_desc
        best_move = None
        if ev["best_uci"]:
            try:
                best_move = chess.Move.from_uci(ev["best_uci"])
            except Exception:
                best_move = None
        if best_move is not None and not ev["played_is_best"]:
            best_pv = pos_b["lines"][0]["pv"] if pos_b.get("lines") else []
            best_desc = motifs.describe_move(b, best_move)
            bgain = best_desc.get("capture_gain")
            breply_gain = 0
            if len(best_pv) >= 2:
                try:
                    btmp = b.copy(stack=False)
                    btmp.push(best_move)
                    breply_gain = motifs.reply_material_gain(btmp, best_pv[1])
                except Exception:
                    breply_gain = 0
            if ((bgain is not None and bgain <= -150) or breply_gain >= 180) and "Sacrifice" not in best_desc["tags"]:
                best_desc["tags"].append("Sacrifice")

        prev_opp_error = bool(plies) and plies[-1]["color"] != mover and (
            plies[-1]["severity"] in ("mistake", "blunder") or plies[-1]["label"] == "miss")
        _sac_piece = b.piece_at(mv.from_square)
        _already_lost = bool(_sac_piece and any(
            motifs.PIECE_VAL[b.piece_at(a).piece_type] < motifs.PIECE_VAL[_sac_piece.piece_type]
            for a in chess.scan_forward(b.attackers(not b.turn, mv.from_square).mask)))
        piece_sacrifice = bool(sacrifice and not _already_lost and (
            (_sac_piece is not None and _sac_piece.piece_type != chess.PAWN)
            or (min(_sac_deltas) if _sac_deltas else 0) <= -250))
        is_retreat = (chess.square_rank(mv.to_square) < chess.square_rank(mv.from_square)) if mover_bool == chess.WHITE else (chess.square_rank(mv.to_square) > chess.square_rank(mv.from_square))
        is_recapture = bool(i > 0 and b.is_capture(mv) and move_objs[i - 1].to_square == mv.to_square)
        cls = metrics.classify(
            ev, pos_b, sacrifice=sacrifice, rating=mover_rating,
            prev_opp_error=prev_opp_error, played_tags=played_desc["tags"],
            best_tags=best_desc["tags"], piece_sacrifice=piece_sacrifice,
            is_retreat=is_retreat, is_recapture=is_recapture,
        )
        refute_tags: list[str] = []
        refute_san = None
        is_error_move = cls["severity"] in ("inaccuracy", "mistake", "blunder") or cls["missed_win"] or cls["missed_mate"]
        if is_error_move and pos_a.get("lines"):
            try:
                ref_move = chess.Move.from_uci(pos_a["lines"][0]["move"])
                rdesc = motifs.describe_move(b_after, ref_move)
                refute_tags = rdesc["tags"]
                refute_san = rdesc.get("san")
            except Exception:
                refute_tags = []

        themes: list[str] = []
        if is_error_move or cls["label"] in ("miss", "inaccuracy", "mistake", "blunder"):
            themes = motifs.themes_for_error(
                played_desc["tags"], refute_tags, best_desc["tags"],
                missed_mate=cls["missed_mate"], missed_win=cls["missed_win"], severity=cls["severity"],
            )

        # Clock / time spent for this move (works for both sides; features only for user).
        clock = mrec.get("clock")
        spent = None
        if clock is not None and prev_clock[mover_bool] is not None:
            spent = max(0.0, prev_clock[mover_bool] + inc - float(clock))
        if clock is not None:
            prev_clock[mover_bool] = float(clock)

        features = None
        if mover == user_color:
            features = compute_features(
                b, mv, user_color=user_color, ply=i + 1, state=state[mover_bool],
                clock=float(clock) if clock is not None else None, spent=spent,
                base_seconds=base_sec, inc_seconds=inc,
            )
            features["sacrifice"] = bool(cls["sacrifice"])
            features["is_check"] = bool(played_desc.get("gives_check"))
            features["is_capture"] = bool(features["is_capture"])
            # Tactical rating of the move for playstyle aggregation.
            features["tactical_motif"] = any(
                t in ("Fork", "Pin", "Skewer", "Discovered attack", "Discovered check", "Double check",
                      "Sacrifice", "Removing the defender", "Back-rank mate", "Smothered mate", "Promotion")
                for t in played_desc["tags"]
            )
            features["eval_before_user"] = round(
                metrics.effective_cp_mover(pos_b, mover), 1
            )

        # Update per-color move state after features.
        st = state[mover_bool]
        piece = b.piece_at(mv.from_square)
        ptype = piece.piece_type if piece else None
        if b.is_castling(mv):
            st["castled"] = True
            st["castled_move"] = b.fullmove_number
        elif ptype == chess.KING and not st["castled"]:
            st["king_moved"] = True
        if ptype == chess.QUEEN and (i + 1) <= 10:
            st["early_queen"] = True

        ply = {
            "ply": i + 1,
            "move_num": (i // 2) + 1,
            "color": mover,
            "san": san,
            "uci": played,
            "phase": phase,
            "label": cls["label"],
            "severity": cls["severity"],
            "acc": ev["acc"],
            "delta_win": ev["delta_win"],
            "win_before": ev["win_before"],
            "win_after": ev["win_after"],
            "cp_loss": ev["cp_loss_capped"],
            "best_uci": ev["best_uci"],
            "best_san": ev["best_san"],
            "played_is_best": ev["played_is_best"],
            "missed_mate": cls["missed_mate"],
            "missed_win": cls["missed_win"],
            "brilliant": cls["brilliant"],
            "great": cls["great"],
            "tricky": cls["tricky"],
            "sacrifice": cls["sacrifice"],
            "only_move": cls["only_move"],
            "tags": played_desc["tags"],
            "missed_tags": best_desc["tags"] if not ev["played_is_best"] else [],
            "refute_san": refute_san,
            "refute_tags": refute_tags,
            "themes": themes,
            "features": features,
        }
        plies.append(ply)

    for i in range(n + 1):
        positions[i].pop("_internal", None)

    user_sum = metrics.summarize_plies(plies, user_color)
    opp_color = metrics.other_color(user_color)
    opp_sum = metrics.summarize_plies(plies, opp_color)

    # Opening-phase accuracy for the user and eval after move 10 (ply 20).
    opening_acc = user_sum.get("phase_accuracy", {}).get("opening")
    eval_after_move10 = None
    for i in (20, 19, 21, 18):
        if i < len(positions):
            eval_after_move10 = {"cp": positions[i]["cp"], "mate": positions[i].get("mate")}
            break
    # Eval at the user's opening exit: last position whose phase (before next move) is opening.
    user_open_plies = [p for p in plies if p["color"] == user_color and p["phase"] == "opening"]
    open_eval_user = None
    if user_open_plies:
        last_ply = user_open_plies[-1]["ply"]
        if last_ply < len(positions):
            open_eval_user = positions[last_ply]["cp"]  # White POV after user's last opening move
    deep_count = sum(1 for pos in positions if pos.get("deep"))

    result = {
        "game_id": game["id"],
        "username": username.lower(),
        "sig": sig,
        "cls": CLS_VERSION,
        "preset": preset_name,
        "base_depth": preset["base_depth"],
        "critical_depth": preset["critical_depth"],
        "engine": str(getattr(engine, "id", {}).get("name", "Stockfish")) if isinstance(getattr(engine, "id", None), dict) else "Stockfish",
        "analyzed_at": int(time.time()),
        "time_ms": int((time.time() - t0) * 1000),
        "positions": [_public_position(positions[i], i, fens[i]) for i in range(n + 1)],
        "plies": plies,
        "summary": {
            "user_color": user_color,
            "user_rating": game.get("user_rating"),
            "opp_rating": game.get("opp_rating"),
            "user": user_sum,
            "opp": opp_sum,
            "opening_acc": opening_acc,
            "eval_after_move10": eval_after_move10,
            "open_eval_white_pov": open_eval_user,
            "deep_positions": deep_count,
            "total_positions": n + 1,
            "plies": n,
        },
    }
    return result


# ----------------------------------------------------------------------------
# Worker entry point
# ----------------------------------------------------------------------------
def _worker_task(args: tuple[str, dict, str]) -> tuple[str, dict | None, str | None]:
    game_id, game, preset_name = args
    global _ENGINE
    try:
        if _ENGINE is None:
            _restart_engine()
        if _ENGINE is None:
            raise RuntimeError("Engine unavailable in worker")
        res = analyze_game(_ENGINE, game, preset_name)
        return game_id, res, None
    except Exception:
        err = traceback.format_exc(limit=4)
        _restart_engine()
        return game_id, None, err


# ----------------------------------------------------------------------------
# Parallel orchestration with resume
# ----------------------------------------------------------------------------
def is_analyzed(username: str, game_id: str, sig: str) -> bool:
    p = analysis_path(username, game_id)
    if not p.exists():
        return False
    try:
        with open(p, "r", encoding="utf-8") as fh:
            head = fh.read()
        return '"plies"' in head
    except Exception:
        return False


def _reclassify(data: dict, username: str) -> dict:
    # Re-apply the current classification model to STORED engine evals.
    # No Stockfish involved: pure math over cached positions (milliseconds).
    plies = data.get("plies") or []
    positions = data.get("positions") or []
    sm = data.get("summary") or {}
    uc = sm.get("user_color") or "white"
    ur = sm.get("user_rating")
    orat = sm.get("opp_rating")
    if ur is None or orat is None:
        try:
            from .fetch import load_game_record
            rec = load_game_record(username, data.get("game_id") or "")
            if rec:
                ur = ur if ur is not None else rec.get("user_rating")
                orat = orat if orat is not None else rec.get("opp_rating")
        except Exception:
            pass
    for i, pl in enumerate(plies):
        if i + 1 >= len(positions):
            break
        try:
            b = chess.Board(positions[i]["fen"])
            ba = chess.Board(positions[i + 1]["fen"])
            mv = chess.Move.from_uci(pl["uci"])
        except Exception:
            continue
        mover = pl.get("color") or ("white" if b.turn == chess.WHITE else "black")
        rating = ur if mover == uc else orat
        pos_b, pos_a = positions[i], positions[i + 1]
        ev = metrics.move_eval(pos_b, pos_a, mover, pl["uci"], rating=rating)
        reply_uci = pos_a["lines"][0]["move"] if pos_a.get("lines") else None
        reply_gain = motifs.reply_material_gain(ba, reply_uci)
        played_desc = motifs.describe_move(b, mv)
        gain = played_desc.get("capture_gain")
        _pv_line = [mv.uci()] + (pos_a["lines"][0]["pv"] if pos_a.get("lines") else [])
        _sac_deltas = motifs.pv_material_profile(b, _pv_line, b.turn, max_plies=8)
        sacrifice = motifs.is_sacrifice_profile(_sac_deltas, threshold=-180)
        if sacrifice and "Sacrifice" not in played_desc["tags"]:
            played_desc["tags"].append("Sacrifice")
        best_desc = played_desc
        if ev["best_uci"] and not ev["played_is_best"]:
            try:
                bm = chess.Move.from_uci(ev["best_uci"])
                best_desc = motifs.describe_move(b, bm)
                bpv = pos_b["lines"][0]["pv"] if pos_b.get("lines") else []
                bg = best_desc.get("capture_gain")
                brg = 0
                if len(bpv) >= 2:
                    bt = b.copy(stack=False)
                    bt.push(bm)
                    brg = motifs.reply_material_gain(bt, bpv[1])
                if ((bg is not None and bg <= -150) or brg >= 180) and "Sacrifice" not in best_desc["tags"]:
                    best_desc["tags"].append("Sacrifice")
            except Exception:
                best_desc = played_desc
        prev = plies[i - 1] if i else None
        prev_opp_error = bool(prev) and prev.get("color") != mover and (
            prev.get("severity") in ("mistake", "blunder") or prev.get("label") == "miss")
        sp = b.piece_at(mv.from_square)
        _already_lost = bool(sp and any(
            motifs.PIECE_VAL[b.piece_at(a).piece_type] < motifs.PIECE_VAL[sp.piece_type]
            for a in chess.scan_forward(b.attackers(not b.turn, mv.from_square).mask)))
        piece_sac = bool(sacrifice and not _already_lost and (
            (sp is not None and sp.piece_type != chess.PAWN)
            or (min(_sac_deltas) if _sac_deltas else 0) <= -250))
        retreat = (chess.square_rank(mv.to_square) < chess.square_rank(mv.from_square)) if b.turn == chess.WHITE else (chess.square_rank(mv.to_square) > chess.square_rank(mv.from_square))
        recapture = bool(i > 0 and b.is_capture(mv) and chess.Move.from_uci(plies[i - 1]["uci"]).to_square == mv.to_square)
        cls = metrics.classify(
            ev, pos_b, sacrifice=sacrifice, rating=rating,
            prev_opp_error=prev_opp_error, played_tags=played_desc["tags"],
            best_tags=best_desc["tags"], piece_sacrifice=piece_sac,
            is_retreat=retreat, is_recapture=recapture,
        )
        pl.update({
            "label": cls["label"], "severity": cls["severity"], "acc": ev["acc"],
            "delta_win": ev["delta_win"], "win_before": ev["win_before"],
            "win_after": ev["win_after"], "cp_loss": ev["cp_loss_capped"],
            "missed_mate": cls["missed_mate"], "missed_win": cls["missed_win"],
            "brilliant": cls["brilliant"], "great": cls["great"],
            "tricky": cls["tricky"], "sacrifice": cls["sacrifice"],
            "only_move": cls["only_move"], "tags": played_desc["tags"],
            "missed_tags": best_desc["tags"] if not ev["played_is_best"] else [],
        })
        if pl.get("features"):
            pl["features"]["sacrifice"] = bool(cls["sacrifice"])
    us = metrics.summarize_plies(plies, uc)
    ops = metrics.summarize_plies(plies, metrics.other_color(uc))
    sm["user"] = us
    sm["opp"] = ops
    sm["opening_acc"] = (us.get("phase_accuracy") or {}).get("opening")
    sm["user_rating"] = ur
    sm["opp_rating"] = orat
    data["summary"] = sm
    data["cls"] = CLS_VERSION
    return data


def migrate_cached(username: str) -> int:
    # Upgrade cached reviews to the current label model WITHOUT re-running
    # Stockfish. Engine evals are kept forever, exactly like chess.com.
    d = analysis_dir(username)
    n = 0
    if not d.exists():
        return 0
    for p in d.glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict) or not data.get("plies") or data.get("cls") == CLS_VERSION:
            continue
        try:
            data = _reclassify(data, username)
            p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            n += 1
        except Exception:
            continue
    return n


def run_analysis(
    username: str,
    games: list[dict],
    preset_name: str = "deep",
    *,
    workers: int | None = None,
    refresh: bool = False,
    progress=None,
    max_games: int | None = None,
    should_stop=None,
) -> dict:
    """Analyze games (list of full game records) that are missing or stale.

    `progress` receives keyword updates: stage, message, done, total, failed,
    game, eta_seconds, elapsed, game_id.
    """
    if preset_name not in config.PRESETS:
        raise ValueError(f"Unknown preset: {preset_name}")
    config.ensure_dirs()
    adir = analysis_dir(username)
    adir.mkdir(parents=True, exist_ok=True)
    sig = preset_sig(preset_name)
    preset = config.PRESETS[preset_name]
    migrate_cached(username)

    def note(msg, **kw):
        if progress:
            progress("analyzing", msg, **kw)

    pending = []
    for g in games:
        if refresh or not is_analyzed(username, g["id"], sig):
            pending.append(g)
    total_all = len(games)
    already = total_all - len(pending)
    if max_games is not None:
        pending = pending[:max_games]
    failed: list[dict] = []
    if not pending:
        note("All games already analyzed with this preset", done=total_all, total=total_all, failed=0, elapsed=0.0)
        return {"analyzed": 0, "skipped": already, "failed": [], "total": total_all}

    engine_path = str(config.ensure_engine())
    if workers is None:
        cpu = os.cpu_count() or 4
        workers = max(1, min(8, cpu - 2 if cpu >= 8 else cpu))
    workers = max(1, int(workers))
    total = len(pending)
    t0 = time.time()
    note(
        f"Starting deep analysis of {total} games with {preset['label']} preset "
        f"(base d{preset['base_depth']} -> critical d{preset['critical_depth']}, {workers} workers)",
        done=already, total=total_all, failed=0, elapsed=0.0, pending=total, already=already,
    )
    done = 0
    last_flush = 0.0
    ex = ProcessPoolExecutor(max_workers=workers, initializer=_worker_init, initargs=(engine_path, preset["hash_mb"]))
    cancelled = False
    try:
        futures = {ex.submit(_worker_task, (g["id"], g, preset_name)): g for g in pending}
        while futures:
            if should_stop and should_stop():
                cancelled = True
                break
            done_set, _ = wait(list(futures), timeout=0.5, return_when=FIRST_COMPLETED)
            for fut in done_set:
                g = futures.pop(fut)
                try:
                    gid, res, err = fut.result()
                except Exception as e:
                    gid, res, err = g["id"], None, f"worker crashed: {e}"
                if err or res is None:
                    failed.append({"id": gid, "error": (err or "unknown").splitlines()[-1], "trace": err})
                    note(f"Failed {gid}: {(err or '').splitlines()[-1] if err else 'unknown'}", done=already + done, total=total_all, failed=len(failed), elapsed=time.time() - t0, last_failed=gid)
                else:
                    tmp = analysis_path(username, gid).with_suffix(".tmp")
                    tmp.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
                    tmp.replace(analysis_path(username, gid))
                    done += 1
                    elapsed = time.time() - t0
                    eta = (elapsed / done) * (total - done) if done else None
                    note(
                        f"Analyzed {g.get('opening', 'game')[:42]} - {g.get('user_result')} ({g.get('ply_count')} plies)",
                        done=already + done, total=total_all, failed=len(failed), elapsed=elapsed,
                        eta_seconds=eta, game_id=gid, last_rate=round(done / elapsed, 2) if elapsed > 0 else None,
                        game_time_ms=res.get("time_ms"), analyzed_now=done, pending_total=total, already=already,
                    )
        if cancelled:
            for fut in futures:
                fut.cancel()
            note(
                f"Analysis cancelled: {done} games analyzed so far",
                done=already + done, total=total_all, failed=len(failed), elapsed=time.time() - t0, cancelled=True,
            )
    finally:
        # Workers own a python-chess asyncio engine loop whose shutdown can hang
        # on Windows; terminate them once all work is done or after a cancel.
        try:
            if hasattr(ex, "terminate_workers"):
                ex.terminate_workers()
                ex.shutdown(wait=True, cancel_futures=cancelled)
            else:
                ex.shutdown(wait=False, cancel_futures=True)
                import multiprocessing
                for child in multiprocessing.active_children():
                    child.terminate()
        except Exception:
            pass
    elapsed = time.time() - t0
    if cancelled:
        return {"analyzed": done, "skipped": already, "failed": failed, "total": total_all, "elapsed": elapsed, "cancelled": True}
    note(
        f"Analysis finished: {done} analyzed, {len(failed)} failed, {already} cached",
        done=already + done, total=total_all, failed=len(failed), elapsed=elapsed, finished=True,
    )
    return {"analyzed": done, "skipped": already, "failed": failed, "total": total_all, "elapsed": elapsed}

