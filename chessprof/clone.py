"""Behavioral clone of a profiled player.

This is NOT an Elo-limited engine. It is a policy that reproduces the player's
measured behaviour on top of a Stockfish candidate generator:

  * repertoire (exact position / move-sequence prefix / pawn structure)
  * per-phase, per-state, per-clock, per-move-number error distributions
  * motif-conditioned failure modes (hanging pieces, back rank, missed wins)
  * opportunism (punish rate, free-capture rate, sacrifice soundness)
  * conversion / defence / endgame-type technique
  * style move-mix and positional preferences from board features
  * clock habits (think-time distribution, instant moves, flag rate)

Every knob is read from the computed profile; nothing is hand-tuned per player.
"""
from __future__ import annotations

import atexit
import json
import math
import random
import threading
import time
import uuid
from collections import Counter, defaultdict

import chess
import chess.engine

from . import config, metrics, motifs
from .analysis import load_all_analyses
from .features import (
    phase_of, endgame_type, piece_activity, pawn_structure, king_safety,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
LABELS = ["best", "excellent", "good", "inaccuracy", "mistake", "blunder"]
ERR = ("inaccuracy", "mistake", "blunder")
BANDS = {"excellent": (0.0, 2.0), "good": (2.0, 5.0), "inaccuracy": (5.0, 10.0),
         "mistake": (10.0, 20.0), "blunder": (20.0, 1e9)}
PRIOR = {"best": .34, "excellent": .30, "good": .16, "inaccuracy": .12, "mistake": .06, "blunder": .02}
STATE_BANDS = [("winning", 80.0, 101.0), ("better", 60.0, 80.0), ("balanced", 40.0, 60.0),
               ("worse", 20.0, 40.0), ("losing", -1.0, 20.0)]
MOVE_BUCKETS = [("1-10", 1, 10), ("11-20", 11, 20), ("21-30", 21, 30),
                ("31-40", 31, 40), ("41-60", 41, 60), ("61+", 61, 10**6)]
CLOCK_BUCKETS = [("0-5%", 0.0, .05), ("5-10%", .05, .10), ("10-20%", .10, .20),
                 ("20-40%", .20, .40), ("40-70%", .40, .70), ("70-100%", .70, 1.01)]
PLAY_DIR = config.DATA_DIR / "play"

_ENGINE = None
_ENGINE_LOCK = threading.Lock()
_MODELS: dict[str, tuple] = {}
_MODEL_LOCK = threading.Lock()
_SESSIONS: dict[str, dict] = {}
_SESS_LOCK = threading.Lock()


def _clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def _norm(d):
    s = sum(d.values()) or 1.0
    return {k: v / s for k, v in d.items()}


# ---------------------------------------------------------------------------
# Engine (single shared handle, guarded)
# ---------------------------------------------------------------------------
def _engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = chess.engine.SimpleEngine.popen_uci(str(config.ensure_engine()))
        try:
            _ENGINE.configure({"Threads": 1, "Hash": 64})
        except Exception:
            pass
    return _ENGINE


def _quit_engine():
    global _ENGINE
    try:
        if _ENGINE is not None:
            _ENGINE.quit()
    except Exception:
        pass
    _ENGINE = None


atexit.register(_quit_engine)


def _analyse(board, depth, multipv, root_moves=None):
    with _ENGINE_LOCK:
        for attempt in (0, 1):
            try:
                eng = _engine()
                kw = {"multipv": int(max(1, multipv))}
                if root_moves is not None:
                    kw["root_moves"] = list(root_moves)
                raw = eng.analyse(board, chess.engine.Limit(depth=int(depth), time=1.6), **kw)
                return raw if isinstance(raw, list) else [raw]
            except Exception:
                _quit_engine()
                if attempt:
                    raise
    return []


def _white_cp_mate(score):
    sw = score.white()
    m = sw.mate()
    if m is not None:
        if m == 0:
            v = sw.score(mate_score=12000) or 0
            return (12000 if v > 0 else -12000), 0
        return int((12000 - 100 * min(abs(m), 60)) * (1 if m > 0 else -1)), int(m)
    return int(_clamp(sw.score() or 0, -12000, 12000)), None


def _wp(cp, mate, color):
    if mate is not None:
        w = (100.0 if cp > 0 else 0.0) if mate == 0 else (100.0 if mate > 0 else 0.0)
    else:
        w = metrics.winprob_from_cp(cp)
    return w if color == "white" else 100.0 - w


def _label_for(drop, is_best):
    if is_best:
        return "best"
    for lab in ("excellent", "good", "inaccuracy", "mistake", "blunder"):
        lo, hi = BANDS[lab]
        if lo <= drop < hi:
            return lab
    return "blunder"


# ---------------------------------------------------------------------------
# Repertoire index
# ---------------------------------------------------------------------------
def _pos_key(board):
    return " ".join(board.fen().split()[:4])


def _struct_key(board):
    parts = []
    for color in (chess.WHITE, chess.BLACK):
        parts.append(",".join(str(s) for s in chess.scan_forward(board.pawns & board.occupied_co[color])))
    for color in (chess.WHITE, chess.BLACK):
        parts.append("".join(str(len(board.pieces(pt, color)))
                             for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)))
    parts.append("w" if board.turn == chess.WHITE else "b")
    parts.append(str(board.castling_rights & (chess.BB_A1 | chess.BB_H1 | chess.BB_A8 | chess.BB_H8)))
    return "|".join(parts)


def build_repertoire(username, analyses, index):
    times = {g["id"]: g.get("end_time") or 0 for g in (index or {}).get("games", [])}
    now = time.time()
    exact, struct, prefix = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    meta = defaultdict(list)
    exemplar = {}
    for gid, a in analyses.items():
        uc = a["summary"]["user_color"]
        plies, positions = a.get("plies") or [], a.get("positions") or []
        if not plies or not positions:
            continue
        try:
            b = chess.Board(positions[0]["fen"])
        except Exception:
            b = chess.Board()
        et = times.get(gid) or a.get("analyzed_at") or now
        w_rec = math.exp(-max(0.0, (now - et) / 86400.0) / 240.0)
        seq = []
        for i, p in enumerate(plies):
            if p.get("color") == uc:
                k, ks = _pos_key(b), _struct_key(b)
                w = w_rec * (1.0 if i < 24 else 0.85)
                exact[k][p["uci"]] += w
                struct[ks][p["uci"]] += w * 0.55
                if i < 16:
                    prefix[tuple(seq)][p["uci"]] += w
                meta[k].append({"game_id": gid, "ply": p["ply"], "san": p["san"], "uci": p["uci"],
                                "label": p["label"], "acc": p.get("acc")})
                if p["label"] in ("blunder", "mistake", "miss") and p.get("best_uci"):
                    exemplar[k] = {"played": p["uci"], "best": p["best_uci"], "label": p["label"]}
            try:
                b.push(chess.Move.from_uci(p["uci"]))
            except Exception:
                break
            seq.append(p["uci"])
    return {"exact": dict(exact), "struct": dict(struct), "prefix": dict(prefix),
            "meta": dict(meta), "exemplar": exemplar}


def book_lookup(rep, board, seq):
    k = _pos_key(board)
    if k in rep["exact"]:
        c = rep["exact"][k]
        return {"kind": "exact", "probs": _norm(dict(c)), "weight": sum(c.values()),
                "meta": rep["meta"].get(k, [])[:4], "exemplar": rep["exemplar"].get(k)}
    if len(seq) <= 16:
        for L in range(len(seq), -1, -1):
            key = tuple(seq[:L])
            c = rep["prefix"].get(key)
            if c and sum(c.values()) >= 0.8:
                return {"kind": "prefix", "probs": _norm(dict(c)), "weight": sum(c.values()),
                        "meta": [], "exemplar": None, "depth": L}
    ks = _struct_key(board)
    if ks in rep["struct"]:
        c = rep["struct"][ks]
        return {"kind": "structure", "probs": _norm(dict(c)), "weight": sum(c.values()) * .6,
                "meta": [], "exemplar": None}
    return {"kind": None, "probs": {}, "weight": 0.0, "meta": [], "exemplar": None}


# ---------------------------------------------------------------------------
# Mixtures
# ---------------------------------------------------------------------------
def _mixture(labels, alpha=6.0):
    c = {l: float(labels.get(l, 0)) for l in LABELS}
    c["mistake"] += float(labels.get("miss", 0))
    c["best"] += float(labels.get("brilliant", 0)) + float(labels.get("great", 0))
    c["good"] += float(labels.get("tricky", 0))
    tot = sum(c.values())
    return {l: (c[l] + alpha * PRIOR[l]) / (tot + alpha) for l in LABELS}


def _condition(mix, ctx_werr, base_werr, power=1.0):
    if not base_werr or ctx_werr is None:
        return dict(mix)
    r = _clamp((max(ctx_werr, 0.05) / base_werr) ** power, 0.25, 4.0)
    err = sum(mix[l] for l in ERR)
    ok = 1.0 - err
    err2 = _clamp(err * r, 0.004, 0.90)
    se = err2 / err if err else 0.0
    so = (1 - err2) / ok if ok else 0.0
    return _norm({l: mix[l] * (se if l in ERR else so) for l in LABELS})


def _bucket(items, key, name):
    for it in items or []:
        if it.get(key) == name:
            return it
    return {}


def _state_name(wp):
    for n, lo, hi in STATE_BANDS:
        if lo <= wp < hi:
            return n
    return "balanced"


def _move_bucket(n):
    for name, lo, hi in MOVE_BUCKETS:
        if lo <= n <= hi:
            return name
    return "61+"


def _clock_bucket(f):
    if f is None:
        return None
    for name, lo, hi in CLOCK_BUCKETS:
        if lo <= f < hi:
            return name
    return "70-100%"


# ---------------------------------------------------------------------------
# Model card
# ---------------------------------------------------------------------------
def build_model(username, profile, analyses, index):
    q, t, o, eg, cv = profile["quality"], profile["tactics"], profile["openings"], profile["endgames"], profile["conversion"]
    tm, ps, ft, res, ov, meta = profile["time"], profile["psychology"], profile["features"], profile["results"], profile["overview"], profile["meta"]
    n = max(1, q["moves"])
    rep = build_repertoire(username, analyses, index)

    base_mix = _mixture(q["labels"])
    base_werr = max(0.5, q["rates"]["weighted"])
    phase = {}
    for ph in ("opening", "middlegame", "endgame"):
        g = q["by_phase"].get(ph, {})
        phase[ph] = {"mix": _mixture(g.get("labels") or {}, alpha=8.0) if g.get("moves", 0) >= 12 else dict(base_mix),
                     "werr": g.get("weighted_per_100") or base_werr,
                     "accuracy": g.get("accuracy"), "acpl": g.get("acpl"),
                     "moves": g.get("moves", 0), "blunder": g.get("blunder_per_100", 0.0)}
    state = {}
    for name, _, _ in STATE_BANDS:
        g = q["by_state"].get(name, {})
        state[name] = {"mix": _mixture(g.get("labels") or {}, alpha=8.0) if g.get("moves", 0) >= 12 else None,
                       "werr": g.get("weighted_per_100"), "accuracy": g.get("accuracy"), "moves": g.get("moves", 0)}
    leak_fams = {f["family"] for f in o.get("leaks", [])}
    strong_fams = {f["family"] for f in o.get("strengths", [])}

    controls = []
    games = (index or {}).get("games", [])
    for tc, d in sorted(res["by_time_class"].items(), key=lambda kv: -kv[1]["games"]):
        ctr = Counter(g.get("time_control") for g in games if g.get("time_class") == tc and g.get("time_control"))
        controls.append({"time_class": tc, "games": d["games"], "accuracy": d.get("accuracy"),
                         "score_pct": d.get("score_pct"),
                         "control": (ctr.most_common(1)[0][0] if ctr else ("300+0" if tc == "blitz" else "600+0"))})
    primary = res.get("primary_time_class") or (controls[0]["time_class"] if controls else "blitz")
    default_ctrl = next((c["control"] for c in controls if c["time_class"] == primary), "300+0")

    acc = q.get("accuracy") or 80.0
    think = tm.get("think") or {}
    avg_spent = think.get("avg_spent") or 5.0
    depth = int(_clamp(round(6 + (acc - 60.0) / 6.0 + math.log2(avg_spent + 1.0)), 7, 15))

    conf = _clamp(0.25 + 0.75 * min(1.0, (meta.get("user_moves_analyzed") or 0) / 400.0), 0.25, 1.0)
    sac_total = max(1, t.get("sacrifices_count") or 0)
    mr = ft.get("move_rates") or {}

    targets = {
        "accuracy": acc, "acpl": q.get("acpl") or 30.0, "werr": base_werr,
        "mix": base_mix, "phase": phase, "state": state,
        "move_bucket": {b["bucket"]: b for b in q.get("by_move_bucket", [])},
        "clock": {b["bucket"]: b for b in q.get("by_clock", [])},
        "time_spent": {b["bucket"]: b for b in q.get("by_time_spent", [])},
        "piece": {b["piece"]: b for b in q.get("by_piece", []) if b.get("piece")},
        "endgame_type": {b["type"]: b for b in eg.get("types", [])},
        "time_pressure": q.get("time_pressure") or {},
        "quiet": q.get("quiet") or {}, "forcing": q.get("forcing") or {},
        "punish_rate": t.get("opp_punish_rate") if t.get("opp_punish_rate") is not None else 0.55,
        "free_capture_rate": t.get("free_capture_rate") or 0.0,
        "missed_win_rate": (t.get("missed_wins_count", 0) + t.get("missed_mates_count", 0)) / n,
        "missed_mate_rate": t.get("missed_mates_count", 0) / n,
        "hanging_rate": t.get("hanging_errors", 0) / n,
        "back_rank_rate": t.get("back_rank_errors", 0) / n,
        "themes": {th["theme"]: th.get("per_100", 0.0) for th in t.get("themes", [])},
        "sac_rate": t.get("sacrifice_rate") or 0.0,
        "sound_sac_frac": (t.get("sound_sacrifices", 0) / sac_total) if t.get("sacrifices_count") else 0.7,
        "conversion_rate": cv.get("conversion_rate") if cv.get("conversion_rate") is not None else 0.7,
        "blown_win_rate": cv.get("blown_win_rate") or 0.0,
        "save_rate": cv.get("save_rate") if cv.get("save_rate") is not None else 0.2,
        "endgame_accuracy": eg["overall"].get("accuracy"),
        "style": mr,
        "positional": {k: ft.get(k) for k in (
            "avg_mobility", "avg_center", "avg_space", "avg_doubled", "avg_isolated", "avg_passed",
            "avg_loose", "avg_loose_undefended", "avg_king_shield", "avg_king_open_near",
            "avg_king_zone_attacks", "castled_share_late", "avg_bishop_pair_share",
            "avg_rooks_open", "avg_outposts", "avg_developed_minors", "avg_center_pawns")},
        "think": think, "instant_share": (tm.get("instant_share") or 8.0) / 100.0,
        "fast_share": (tm.get("fast_share") or 20.0) / 100.0,
        "think_by_phase": {r["phase"]: r for r in tm.get("by_phase", [])},
        "timeout_per_100": (tm.get("timeout") or {}).get("per_100_games") or 0.0,
        "flag_risk_share": (tm.get("pace") or {}).get("flag_risk_share") or 0.0,
        "opening": {"leaks": sorted(leak_fams), "strengths": sorted(strong_fams),
                    "accuracy_by_move": {r["move_num"]: r for r in o.get("accuracy_by_move", [])},
                    "families": {f["family"]: f for f in o.get("families", [])},
                    "entropy": o["breadth"].get("entropy_normalized") or 0.6},
        "risk": ps.get("risk") or {},
        "tilt": ps.get("tilt") or {},
        "sessions": ps.get("sessions") or {},
        "color": {c: d for c, d in res.get("by_color", {}).items()},
        "skills": {s["id"]: s["score"] for s in profile.get("skills", [])},
        "form_std": (q.get("accuracy_distribution") or {}).get("std") or 5.0,
    }

    display = {
        "headline": f"{ov.get('archetype','Player')} · {meta.get('games_analyzed',0)} games · {meta.get('user_moves_analyzed',0)} moves analyzed",
        "phase_rows": [{"key": ph, "label": ph.capitalize(), "accuracy": phase[ph]["accuracy"],
                        "acpl": phase[ph]["acpl"], "werr": phase[ph]["werr"],
                        "blunder": phase[ph]["blunder"], "moves": phase[ph]["moves"]}
                       for ph in ("opening", "middlegame", "endgame")],
        "state_rows": [{"key": k, "label": k.capitalize(), "accuracy": state[k]["accuracy"],
                        "werr": state[k]["werr"], "moves": state[k]["moves"]} for k, _, _ in STATE_BANDS],
        "style_rows": [{"key": k, "label": k.replace("_", " ").capitalize(), "target": mr.get(k, 0.0)}
                       for k in ("capture", "check", "pawn", "minor", "rook", "queen", "king", "castle", "sacrifice", "tactical_motif")],
        "motif_rows": [{"theme": th["theme"], "per_100": th.get("per_100", 0.0), "count": th["count"]}
                       for th in t.get("themes", [])[:8]],
        "opening_rows": [{"family": f["family"], "color": f["color"], "games": f["games"],
                          "score": f.get("score_shrunk"), "acc": f.get("opening_accuracy"), "verdict": f["verdict"]}
                         for f in o.get("families", [])[:8]],
        "clock_rows": [{"bucket": b["bucket"], "accuracy": b.get("accuracy"), "moves": b.get("moves", 0)}
                       for b in q.get("by_clock", [])],
        "skill_rows": [{"name": s["name"], "score": s["score"], "grade": s["grade"]} for s in profile.get("skills", [])],
        "gates": [
            {"label": "Punishes opponent errors", "value": targets["punish_rate"], "unit": "%"},
            {"label": "Converts winning positions", "value": targets["conversion_rate"], "unit": "%"},
            {"label": "Saves losing positions", "value": targets["save_rate"], "unit": "%"},
            {"label": "Misses wins / mates", "value": targets["missed_win_rate"], "unit": "%"},
            {"label": "Free-material captures", "value": targets["free_capture_rate"], "unit": "/100"},
            {"label": "Sound sacrifices", "value": targets["sound_sac_frac"], "unit": "%"},
            {"label": "Instant moves (<0.5s)", "value": targets["instant_share"], "unit": "%"},
            {"label": "Losses on time", "value": targets["timeout_per_100"], "unit": "/100"},
        ],
        "notes": [
            "Strength is not an Elo setting: it emerges from the sampled error distribution.",
            f"Search depth {depth} is used only to enumerate human-plausible candidates.",
            "Book moves are replayed at their observed frequencies, including recorded mistakes.",
        ],
    }

    return {"username": username, "generated_at": int(time.time()),
            "games_analyzed": meta.get("games_analyzed", 0), "moves_analyzed": meta.get("user_moves_analyzed", 0),
            "confidence": round(conf, 3), "elo_reference": ov.get("estimated_rating"),
            "archetype": ov.get("archetype"), "primary_time_class": primary,
            "controls": controls, "default_control": default_ctrl,
            "search": {"depth": depth, "multipv": 4, "pool": 22},
            "targets": targets, "display": display, "_rep": rep}


def get_model(username, profile=None, analyses=None, index=None, refresh=False):
    from . import fetch
    key = username.lower()
    with _MODEL_LOCK:
        hit = _MODELS.get(key)
    if hit and not refresh and time.time() - hit[0] < 900:
        return hit[1]
    if index is None:
        index = fetch.load_index(username) or {"games": []}
    if analyses is None:
        analyses = load_all_analyses(username)
    if profile is None:
        from . import profile as profile_mod
        profile = profile_mod.compute_profile(username, rated_only=False, include_comparison=False)
    model = build_model(username, profile, analyses, index)
    with _MODEL_LOCK:
        _MODELS[key] = (time.time(), model)
    return model


def public_model(model):
    return {k: v for k, v in model.items() if not k.startswith("_")}


# ---------------------------------------------------------------------------
# Candidate features
# ---------------------------------------------------------------------------
def _cand_features(board, move, model):
    mover_b = board.turn
    mover = "white" if mover_b else "black"
    enemy = not mover_b
    piece = board.piece_at(move.from_square)
    pt = piece.piece_type if piece else None
    desc = motifs.describe_move(board, move)
    after = board.copy(stack=False)
    after.push(move)
    act_b = piece_activity(board, mover_b)
    act_a = piece_activity(after, mover_b)
    ps_b = pawn_structure(board, mover_b)
    ps_a = pawn_structure(after, mover_b)
    ks_a = king_safety(after, mover_b)
    loose_self = len(motifs.loose_pieces_fast(after, mover_b))
    gain = desc.get("capture_gain")
    reply = None
    try:
        reply = motifs.reply_material_gain(after, None)
    except Exception:
        reply = 0
    sac = bool((gain is not None and gain <= -150))
    themes = []
    tags = desc.get("tags") or []
    if loose_self > len(motifs.loose_pieces_fast(board, mover_b)):
        themes.append("Left a piece hanging")
    if ks_a.get("back_rank") and ks_a.get("shield", 0) <= 1 and len(after.pieces(chess.ROOK, enemy) | after.pieces(chess.QUEEN, enemy)):
        themes.append("Allowed back-rank mate")
    if "Fork" in tags:
        themes.append("Missed fork" if False else "Allowed fork")
    if "Hanging piece" in tags or "Winning capture" in tags:
        themes.append("free_capture")
    name = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop",
            chess.ROOK: "rook", chess.QUEEN: "queen", chess.KING: "king"}.get(pt, "")
    return {
        "piece": name, "is_capture": bool(board.is_capture(move)),
        "is_check": bool(desc.get("gives_check")), "is_castle": bool(board.is_castling(move)),
        "is_promo": bool(move.promotion), "sacrifice": sac,
        "is_pawn": pt == chess.PAWN, "is_minor": pt in (chess.KNIGHT, chess.BISHOP),
        "is_rook": pt == chess.ROOK, "is_queen": pt == chess.QUEEN, "is_king": pt == chess.KING,
        "tactical": any(x in tags for x in ("Fork", "Pin", "Skewer", "Discovered attack",
                                            "Discovered check", "Double check", "Sacrifice",
                                            "Removing the defender", "Back-rank mate", "Promotion")),
        "d_center": act_a["center"] - act_b["center"],
        "d_space": act_a["space"] - act_b["space"],
        "d_mobility": act_a["mobility"] - act_b["mobility"],
        "d_doubled": ps_a["doubled"] - ps_b["doubled"],
        "d_isolated": ps_a["isolated"] - ps_b["isolated"],
        "d_passed": ps_a["passed"] - ps_b["passed"],
        "loose_self": loose_self, "back_rank": bool(ks_a.get("back_rank")),
        "shield": ks_a.get("shield", 0), "zone_attacks": ks_a.get("zone_attacks", 0),
        "developed": act_a["developed_minors"], "outposts": act_a["outposts"],
        "rooks_open": act_a["rooks_open"], "bishop_pair": bool(act_a["bishop_pair"]),
        "themes": themes, "tags": tags, "capture_gain": gain or 0,
        "early_queen": pt == chess.QUEEN and board.fullmove_number <= 6,
        "mate_threat": bool(after.is_checkmate()),
    }


def _utility(f, model, ctx, book_p, live_mix):
    tg = model["targets"]
    pos = tg["positional"]
    style = tg["style"]
    u = 0.0
    if book_p > 0:
        u += 2.6 * math.log(book_p + 1e-4)
    flags = {"capture": f["is_capture"], "check": f["is_check"], "pawn": f["is_pawn"],
             "minor": f["is_minor"], "rook": f["is_rook"], "queen": f["is_queen"],
             "king": f["is_king"], "castle": f["is_castle"], "sacrifice": f["sacrifice"],
             "tactical_motif": f["tactical"]}
    for k, on in flags.items():
        if not on:
            continue
        target = max(0.5, float(style.get(k, 0.0)))
        live = max(0.5, float(live_mix.get(k, target)))
        u += 1.1 * math.log(target / live)
    u += 0.10 * f["d_center"] * (1.0 if (pos.get("avg_center") or 6) >= 6 else 0.6)
    u += 0.05 * f["d_space"]
    u += 0.035 * f["d_mobility"]
    dmg_tol = _clamp(((pos.get("avg_doubled") or .3) + (pos.get("avg_isolated") or .4)) / 1.2, .2, 1.6)
    u -= (0.35 * f["d_doubled"] + 0.28 * f["d_isolated"]) * (1.7 - dmg_tol)
    u += 0.30 * f["d_passed"]
    loose_tol = _clamp((pos.get("avg_loose") or .7) / 1.0, .2, 2.0)
    u -= 0.55 * f["loose_self"] * _clamp(1.6 - loose_tol, .2, 1.6)
    u -= 0.18 * f["zone_attacks"] * _clamp(1.4 - (pos.get("avg_king_zone_attacks") or 1.8) / 2.0, .1, 1.4)
    if f["is_castle"]:
        u += 1.4 * _clamp((pos.get("castled_share_late") or 80.0) / 80.0, .2, 1.6)
    u += 0.22 * f["developed"] * _clamp((pos.get("avg_developed_minors") or 3.0) / 3.0, .4, 1.5)
    if f["early_queen"]:
        u += 1.2 * _clamp((tg["risk"].get("early_queen_game_share") or 3.0) / 12.0, 0.0, 1.2) - 0.5
    if "free_capture" in f["themes"]:
        u += 0.9 * _clamp((tg["free_capture_rate"] or 0.0) / 2.0, .1, 2.0)
    if f["sacrifice"]:
        rate = _clamp((tg["sac_rate"] or 0.0) / 2.0, .05, 2.0)
        sound_ok = f["capture_gain"] >= -250
        match = 1.0 if sound_ok else _clamp(1.0 - tg["sound_sac_frac"], 0.05, 1.0)
        u += 1.1 * rate * match
    if "Left a piece hanging" in f["themes"]:
        u -= 1.5 * _clamp(1.0 - (tg["hanging_rate"] or 0.0) * 12.0, .1, 1.0)
    if "Allowed back-rank mate" in f["themes"]:
        u -= 1.2 * _clamp(1.0 - (tg["back_rank_rate"] or 0.0) * 20.0, .1, 1.0)
    for th in f["themes"]:
        per = tg["themes"].get(th)
        if per:
            u += 0.10 * min(per, 12.0)
    pacc = (tg["piece"].get(f["piece"]) or {}).get("accuracy")
    if pacc is not None and tg["accuracy"]:
        u += 0.02 * (pacc - tg["accuracy"])
    if f["is_pawn"]:
        u += 0.35 * _clamp((tg["risk"].get("pawn_moves_per_game") or 9.0) / 9.0 - 1.0, -.8, .8)
    return u


def _sample_mix(mix, rng):
    r = rng.random()
    acc = 0.0
    for l in LABELS:
        acc += mix.get(l, 0.0)
        if r <= acc:
            return l
    return "excellent"


def _softmax_pick(items, utils, rng, T=0.9):
    mx = max(utils)
    ws = [math.exp((u - mx) / T) for u in utils]
    tot = sum(ws) or 1.0
    r = rng.random() * tot
    acc = 0.0
    for it, w in zip(items, ws):
        acc += w
        if r <= acc:
            return it
    return items[-1]


def _think_time(model, phase, clock_frac, rng):
    tg = model["targets"]
    r = rng.random()
    if r < tg["instant_share"]:
        return rng.uniform(0.15, 0.5)
    if r < tg["fast_share"]:
        return rng.uniform(0.5, 1.5)
    ph = tg["think_by_phase"].get(phase) or {}
    med = ph.get("median_spent") or tg["think"].get("median_spent") or 4.0
    p25 = tg["think"].get("p25_spent") or max(0.8, med * .45)
    p75 = tg["think"].get("p75_spent") or med * 2.0
    sigma = _clamp(math.log(max(p75, med + .1) / max(p25, .3)) / 1.35, .25, 1.3)
    t = rng.lognormvariate(math.log(max(med, .4)), sigma)
    if clock_frac is not None and clock_frac <= 0.10:
        t *= 0.35
    return _clamp(t, 0.1, 90.0)


# ---------------------------------------------------------------------------
# The policy
# ---------------------------------------------------------------------------
def choose_move(model, board, seq, rng, ctx=None, live_mix=None, mode="clone"):
    """Return (move, explanation dict). ctx supplies clock/state overrides."""
    ctx = ctx or {}
    tg = model["targets"]
    legal = list(board.legal_moves)
    if not legal:
        return None, {"reason": "no legal moves"}
    mover = "white" if board.turn == chess.WHITE else "black"
    phase = phase_of(board)
    move_num = board.fullmove_number
    if len(legal) == 1:
        m = legal[0]
        return m, {"label": "best", "drop": 0.0, "acc": 100.0, "book": {"kind": "forced"},
                   "why": ["Only legal move."], "phase": phase}

    depth = model["search"]["depth"]
    infos = _analyse(board, depth, min(model["search"]["multipv"], len(legal)))
    scored = []
    for inf in infos:
        pv = inf.get("pv") or []
        sc = inf.get("score")
        if pv and sc is not None:
            cp, mate = _white_cp_mate(sc)
            scored.append((pv[0], cp, mate))
    if not scored:
        m = rng.choice(legal)
        return m, {"label": "good", "drop": 0.0, "acc": 90.0, "book": {"kind": None},
                   "why": ["Engine unavailable; fallback move."], "phase": phase}
    best_move, best_cp, best_mate = scored[0]
    wp_before = _wp(best_cp, best_mate, mover)
    state = _state_name(wp_before)

    book = book_lookup(model["_rep"], board, seq)
    if mode == "book" and book["weight"] >= 0.4:
        pick = _softmax_pick(list(book["probs"].keys()),
                             [math.log(p + 1e-4) for p in book["probs"].values()], rng, 0.35)
        try:
            m = chess.Move.from_uci(pick)
            if m in board.legal_moves:
                return m, {"label": "book", "drop": 0.0, "acc": None, "book": book,
                           "why": [f"Book-only mode: {book['kind']} hit, replayed their move."], "phase": phase}
        except Exception:
            pass
    if mode == "engine":
        return best_move, {"label": "best", "drop": 0.0, "acc": 100.0, "book": book,
                           "why": ["Engine reference mode: strongest move."], "phase": phase}

    # ---- candidate pool -------------------------------------------------
    pool = [m for m, _, _ in scored]
    for u, p in book["probs"].items():
        try:
            m = chess.Move.from_uci(u)
            if m in board.legal_moves and m not in pool:
                pool.append(m)
        except Exception:
            pass
    for m in legal:
        if (board.is_capture(m) or board.gives_check(m) or board.is_castling(m)) and m not in pool:
            pool.append(m)
    quiets = [m for m in legal if m not in pool]
    rng.shuffle(quiets)
    pool.extend(quiets[:max(0, model["search"]["pool"] - len(pool))])
    pool = pool[:model["search"]["pool"]]

    pinfos = _analyse(board, depth, len(pool), root_moves=pool)
    evals = {}
    for inf in pinfos:
        pv = inf.get("pv") or []
        sc = inf.get("score")
        if pv and sc is not None:
            cp, mate = _white_cp_mate(sc)
            evals[pv[0]] = (cp, mate)
    for m, cp, mate in scored:
        evals.setdefault(m, (cp, mate))

    cands = []
    for m in pool:
        if m not in evals:
            continue
        cp, mate = evals[m]
        wp_after = _wp(cp, mate, mover)
        drop = max(0.0, wp_before - wp_after)
        is_best = (m == best_move)
        f = _cand_features(board, m, model)
        cands.append({"move": m, "cp": cp, "mate": mate, "wp": wp_after, "drop": drop,
                      "label": _label_for(drop, is_best), "acc": metrics.accuracy_from_drop(drop),
                      "f": f, "book_p": book["probs"].get(m.uci(), 0.0),
                      "secures_win": wp_after >= 90.0, "mates": f["mate_threat"]})
    if not cands:
        return best_move, {"label": "best", "drop": 0.0, "acc": 100.0, "book": book,
                           "why": ["Fallback to engine best."], "phase": phase}

    # ---- conditioned mixture -------------------------------------------
    ph = tg["phase"].get(phase) or {"mix": tg["mix"], "werr": tg["werr"]}
    mix = dict(ph["mix"])
    base_werr = max(0.5, ph["werr"])
    why = [f"{phase} profile: {ph['accuracy'] if ph['accuracy'] is not None else tg['accuracy']:.1f}% accuracy, {base_werr:.1f} weighted errors/100."]
    st = tg["state"].get(state) or {}
    if st.get("mix"):
        mix = _condition(mix, st.get("werr"), base_werr, 0.9)
        why.append(f"{state} positions: their accuracy {st['accuracy']:.1f}%." if st.get("accuracy") is not None else f"{state} state conditioning.")
    mb = tg["move_bucket"].get(_move_bucket(move_num)) or {}
    if mb.get("moves", 0) >= 10:
        mix = _condition(mix, mb.get("weighted_per_100"), base_werr, 0.6)
    cf = ctx.get("clock_frac")
    cb = tg["clock"].get(_clock_bucket(cf)) if cf is not None else None
    if cb and cb.get("moves", 0) >= 8:
        mix = _condition(mix, cb.get("weighted_per_100"), base_werr, 0.8)
        why.append(f"Clock {(_clock_bucket(cf) or '')}: their accuracy {cb['accuracy']:.1f}%." if cb.get("accuracy") is not None else "Clock conditioning applied.")
    if ctx.get("time_trouble"):
        tp = tg["time_pressure"]
        if tp.get("trouble", {}).get("moves", 0) >= 8:
            mix = _condition(mix, tp["trouble"].get("weighted_per_100"), base_werr, 1.0)
            why.append("Time trouble: measured accuracy delta applied.")
    fam = ctx.get("family")
    if fam and fam in tg["opening"]["leaks"]:
        mix = _condition(mix, base_werr * 1.6, base_werr, 1.0)
        why.append(f"{fam} is a flagged opening leak for them.")
    elif fam and fam in tg["opening"]["strengths"]:
        mix = _condition(mix, base_werr * 0.7, base_werr, 1.0)
    if phase == "endgame":
        et = endgame_type(board)
        g = tg["endgame_type"].get(et) or {}
        if g.get("moves", 0) >= 8:
            mix = _condition(mix, g.get("weighted_per_100"), base_werr, 0.9)
            why.append(f"{et}: their accuracy {g['accuracy']:.1f}%." if g.get("accuracy") is not None else f"{et} conditioning.")
    col = tg["color"].get(mover) or {}
    if col.get("accuracy") is not None and tg["accuracy"]:
        mix = _condition(mix, base_werr * _clamp(tg["accuracy"] / max(col["accuracy"], 1.0), .6, 1.6), base_werr, 0.5)
    if ctx.get("form_offset"):
        mix = _condition(mix, base_werr * _clamp(1.0 - ctx["form_offset"] / 25.0, .4, 2.2), base_werr, 0.7)

    # ---- gates ----------------------------------------------------------
    allowed = None
    if ctx.get("opp_drop") is not None and ctx["opp_drop"] >= 12.0:
        if rng.random() < tg["punish_rate"]:
            allowed = {"best", "excellent", "good"}
            why.append(f"They punish {tg['punish_rate']*100:.0f}% of opponent errors — punishing here.")
        else:
            why.append(f"They miss {100-tg['punish_rate']*100:.0f}% of opponent errors — no forced punish.")
    if wp_before >= 80.0:
        if rng.random() >= tg["conversion_rate"]:
            allowed = {"good", "inaccuracy", "mistake", "blunder"}
            why.append(f"Conversion rate {tg['conversion_rate']*100:.0f}% — a slip is allowed here.")
        else:
            allowed = {"best", "excellent", "good"}
            why.append(f"Converting ({tg['conversion_rate']*100:.0f}% measured).")
    if wp_before <= 20.0 and st.get("mix"):
        mix = dict(st["mix"])
        why.append(f"Defence: they save {tg['save_rate']*100:.0f}% of losing positions.")
    if any(c["mates"] or c["secures_win"] for c in cands) and rng.random() < tg["missed_win_rate"] * 3.0:
        cands = [c for c in cands if not (c["mates"] or c["secures_win"])] or cands
        why.append(f"Missed-win tendency ({tg['missed_win_rate']*100:.1f}% of moves) — declined the forced continuation.")

    # ---- book authority -------------------------------------------------
    if book["kind"] == "exact" and book["weight"] >= 0.3:
        pick = _softmax_pick(list(book["probs"].keys()),
                             [math.log(p + 1e-4) for p in book["probs"].values()], rng, 0.4)
        try:
            m = chess.Move.from_uci(pick)
            if m in board.legal_moves:
                c = next((x for x in cands if x["move"] == m), None)
                ex = book.get("exemplar")
                # Reuse the recorded quality for this exact position+move so the
                # clone reproduces the player's measured label/accuracy.
                rec_label = None
                rec_acc = None
                meta_list = book.get("meta") or []
                move_meta = [x for x in meta_list if x.get("uci") == pick] or meta_list
                if move_meta:
                    labs = [x.get("label") for x in move_meta if x.get("label")]
                    if labs:
                        rec_label = max(set(labs), key=labs.count)
                    accs = [x.get("acc") for x in move_meta if x.get("acc") is not None]
                    if accs:
                        rec_acc = sum(accs) / len(accs)
                w = [f"Repertoire: exact position seen {book['weight']:.1f}× (weighted) — replaying their move."]
                if ex:
                    w.append(f"They played this and it was a {ex['label']}; the clone repeats it.")
                return m, {"label": (rec_label or (c["label"] if c else "book")),
                           "drop": (c["drop"] if c else 0.0),
                           "acc": (rec_acc if rec_acc is not None else (c["acc"] if c else None)),
                           "book": book, "why": w, "phase": phase, "state": state,
                           "wp_before": wp_before, "cp": (c["cp"] if c else None)}
        except Exception:
            pass

    # ---- class sampling -------------------------------------------------
    target = _sample_mix(mix, rng)
    if allowed:
        m2 = _norm({l: (mix[l] if l in allowed else 0.0) for l in LABELS})
        target = _sample_mix(m2, rng)
    pool_c = [c for c in cands if c["label"] == target]
    if not pool_c:
        order = LABELS.index(target)
        pool_c = sorted(cands, key=lambda c: abs(LABELS.index(c["label"]) - order))[:4]
        why.append(f"No {target}-class move available; nearest class used.")
    else:
        why.append(f"Sampled quality class '{target}' from their conditioned distribution.")

    lm = live_mix or {}
    utils = [_utility(c["f"], model, ctx, c["book_p"], lm) + rng.gauss(0, .12) for c in pool_c]
    pick = _softmax_pick(pool_c, utils, rng)
    if pick["book_p"] > 0:
        why.append(f"Repertoire preference ({book['kind']}) contributed.")
    if pick["f"]["sacrifice"]:
        why.append(f"Sacrifice rate {tg['sac_rate']:.1f}/100 with {tg['sound_sac_frac']*100:.0f}% soundness.")
    return pick["move"], {"label": pick["label"], "drop": round(pick["drop"], 2),
                          "acc": round(pick["acc"], 2), "cp": pick["cp"], "mate": pick["mate"],
                          "book": {k: v for k, v in book.items() if k != "probs"},
                          "book_p": round(pick["book_p"], 3), "why": why, "phase": phase,
                          "state": state, "wp_before": round(wp_before, 1),
                          "wp_after": round(pick["wp"], 1), "target_label": target,
                          "mix": {k: round(v, 3) for k, v in mix.items()}}


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------
def _parse_control(tc):
    try:
        base, _, inc = str(tc).partition("+")
        return float(base), float(inc or 0)
    except Exception:
        return 300.0, 0.0


def _new_stats():
    return {"moves": 0, "acc_sum": 0.0, "cp_sum": 0.0, "labels": {l: 0 for l in LABELS},
            "werr_sum": 0.0, "by_phase": {p: {"moves": 0, "acc_sum": 0.0, "werr_sum": 0.0} for p in ("opening", "middlegame", "endgame")},
            "mix": {k: 0 for k in ("capture", "check", "pawn", "minor", "rook", "queen", "king", "castle", "sacrifice", "tactical_motif")},
            "book_hits": 0, "book_plies": 0, "punish_chances": 0, "punish_taken": 0,
            "win_chances": 0, "win_converted": 0}


def _save(sess):
    try:
        PLAY_DIR.mkdir(parents=True, exist_ok=True)
        (PLAY_DIR / f"{sess['id']}.json").write_text(json.dumps(sess, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def load_session(sid):
    with _SESS_LOCK:
        s = _SESSIONS.get(sid)
    if s:
        return s
    p = PLAY_DIR / f"{sid}.json"
    if p.exists():
        try:
            s = json.loads(p.read_text(encoding="utf-8"))
            with _SESS_LOCK:
                _SESSIONS[sid] = s
            return s
        except Exception:
            return None
    return None


def new_session(username, human_color="w", time_control=None, mode="clone", seed=None, clock=True, model=None):
    model = model or get_model(username)
    hc = "w" if str(human_color).lower().startswith("w") else "b"
    tc = time_control or model["default_control"]
    base, inc = _parse_control(tc)
    seed = int(seed) if seed else random.randrange(1, 2**31)
    board = chess.Board()
    fams = model["targets"]["opening"]["families"]
    sess = {"id": uuid.uuid4().hex[:12], "username": username, "mode": mode, "human_color": hc,
            "time_control": tc, "base": base, "inc": inc, "clock_enabled": bool(clock),
            "start_fen": chess.STARTING_FEN, "fen": board.fen(), "seq": [], "san_moves": [],
            "status": "playing", "winner": None, "clocks": {"w": base, "b": base},
            "turn": "w", "moves": [], "stats": _new_stats(), "seed": seed,
            "form_offset": random.gauss(0, min(6.0, model["targets"]["form_std"] / 2.0)),
            "created_at": int(time.time()), "updated_at": int(time.time()),
            "last_human_drop": None, "last_ts": time.time(),
            "opening": {"family": None, "book_hits": 0, "plies_booked": 0},
            "model_confidence": model["confidence"]}
    with _SESS_LOCK:
        _SESSIONS[sess["id"]] = sess
    _save(sess)
    return sess


def _live_mix(sess):
    n = max(1, sess["stats"]["moves"])
    return {k: 100.0 * v / n for k, v in sess["stats"]["mix"].items()}


def _record(sess, actor, san, uci, info, spent, clock, clock_frac, trouble, board_before):
    st = sess["stats"]
    ply = len(sess["moves"]) + 1
    color = "white" if board_before.turn == chess.WHITE else "black"
    entry = {"ply": ply, "actor": actor, "color": color, "san": san, "uci": uci,
             "label": info.get("label"), "drop": info.get("drop"), "acc": info.get("acc"),
             "cp": info.get("cp"), "wp_before": info.get("wp_before"), "wp_after": info.get("wp_after"),
             "phase": info.get("phase"), "state": info.get("state"),
             "book": (info.get("book") or {}).get("kind"), "why": info.get("why") or [],
             "spent": round(spent, 2) if spent is not None else None,
             "clock": round(clock, 1) if clock is not None else None,
             "clock_frac": round(clock_frac, 3) if clock_frac is not None else None,
             "time_trouble": bool(trouble)}
    sess["moves"].append(entry)
    if actor == "clone":
        st["moves"] += 1
        if info.get("acc") is not None:
            st["acc_sum"] += info["acc"]
        st["cp_sum"] += min(1000.0, max(0.0, (info.get("drop") or 0.0) * 20.0))
        lab = info.get("label")
        if lab in st["labels"]:
            st["labels"][lab] += 1
        w = {"inaccuracy": 1.0, "mistake": 2.0, "blunder": 3.5}.get(lab, 0.0)
        st["werr_sum"] += w
        ph = info.get("phase") or "middlegame"
        if ph in st["by_phase"]:
            st["by_phase"][ph]["moves"] += 1
            if info.get("acc") is not None:
                st["by_phase"][ph]["acc_sum"] += info["acc"]
            st["by_phase"][ph]["werr_sum"] += w
        f = info.get("features") or {}
        for k, on in (("capture", f.get("is_capture")), ("check", f.get("is_check")),
                      ("pawn", f.get("is_pawn")), ("minor", f.get("is_minor")),
                      ("rook", f.get("is_rook")), ("queen", f.get("is_queen")),
                      ("king", f.get("is_king")), ("castle", f.get("is_castle")),
                      ("sacrifice", f.get("sacrifice")), ("tactical_motif", f.get("tactical"))):
            if on:
                st["mix"][k] += 1
        st["book_plies"] += 1
        if (info.get("book") or {}).get("kind"):
            st["book_hits"] += 1
            sess["opening"]["book_hits"] += 1
        if info.get("wp_before") is not None and info["wp_before"] >= 80.0:
            st["win_chances"] += 1
            if (info.get("wp_after") or 0) >= 70.0:
                st["win_converted"] += 1
    sess["updated_at"] = int(time.time())
    return entry


def _finish_if_over(sess, board):
    if board.is_checkmate():
        sess["status"] = "checkmate"
        sess["winner"] = "b" if board.turn == chess.WHITE else "w"
    elif board.is_stalemate():
        sess["status"] = "stalemate"
    elif board.is_insufficient_material() or board.can_claim_fifty_moves() or board.is_repetition(3):
        sess["status"] = "draw"


def fidelity(sess, model):
    tg = model["targets"]
    st = sess["stats"]
    n = max(1, st["moves"])
    live_acc = st["acc_sum"] / n if st["moves"] else None
    live_werr = 100.0 * st["werr_sum"] / n if st["moves"] else None
    live_bl = 100.0 * st["labels"]["blunder"] / n if st["moves"] else None
    live_mk = 100.0 * (st["labels"]["mistake"]) / n if st["moves"] else None
    rows = []

    def row(key, label, target, live, unit, tol, weight=1.0):
        if target is None or live is None:
            rows.append({"key": key, "label": label, "target": target, "live": live,
                         "delta": None, "unit": unit, "ok": None})
            return 0.0
        d = live - target
        rows.append({"key": key, "label": label, "target": round(target, 2), "live": round(live, 2),
                     "delta": round(d, 2), "unit": unit, "ok": abs(d) <= tol})
        return weight * max(0.0, abs(d) - tol)

    pen = 0.0
    pen += row("accuracy", "Move accuracy", tg["accuracy"], live_acc, "%", 4.0, 1.4)
    pen += row("werr", "Weighted errors /100", tg["werr"], live_werr, "", 3.0, 1.0)
    pen += row("blunder", "Blunders /100", tg["phase"]["middlegame"]["blunder"] if tg["phase"]["middlegame"]["moves"] else None, live_bl, "", 1.5, 1.0)
    pen += row("mistake", "Mistakes /100", 100.0 * tg["mix"]["mistake"], live_mk, "", 2.0, .7)
    for ph in ("opening", "middlegame", "endgame"):
        d = st["by_phase"][ph]
        if d["moves"] >= 3:
            pen += row("acc_" + ph, ph.capitalize() + " accuracy", tg["phase"][ph]["accuracy"],
                       d["acc_sum"] / d["moves"], "%", 6.0, .8)
    lm = _live_mix(sess)
    for k in ("capture", "check", "pawn", "minor", "castle"):
        pen += row("mix_" + k, k.capitalize() + " %", tg["style"].get(k), lm.get(k), "%", 6.0, .35)
    bh = 100.0 * st["book_hits"] / max(1, st["book_plies"])
    rows.append({"key": "book", "label": "Repertoire hit rate", "target": None,
                 "live": round(bh, 1), "delta": None, "unit": "%", "ok": None})
    score = _clamp(100.0 - pen, 0.0, 100.0) if st["moves"] >= 3 else None
    return {"score": round(score, 1) if score is not None else None, "rows": rows,
            "clone_moves": st["moves"], "book_hit_pct": round(bh, 1)}


def play_human(sess, uci, model=None):
    model = model or get_model(sess["username"])
    board = chess.Board(sess["fen"])
    try:
        m = chess.Move.from_uci(uci)
    except Exception:
        raise ValueError("Bad move string")
    if m not in board.legal_moves:
        raise ValueError("Illegal move")
    now = time.time()
    elapsed = max(0.0, now - sess.get("last_ts", now))
    before = board.copy()
    san = board.san(m)
    if sess["clock_enabled"]:
        sess["clocks"][sess["human_color"]] = max(0.0, sess["clocks"][sess["human_color"]] - elapsed + sess["inc"])
        if sess["clocks"][sess["human_color"]] <= 0:
            sess["status"] = "timeout"
            sess["winner"] = "b" if sess["human_color"] == "w" else "w"
    # measure the human's error against the engine for punish logic
    depth = max(8, model["search"]["depth"] - 2)
    infos = _analyse(before, depth, 2)
    best_cp = best_mate = None
    if infos and infos[0].get("score") is not None:
        best_cp, best_mate = _white_cp_mate(infos[0]["score"])
    pinf = _analyse(board, depth, 1, root_moves=[m])
    drop = 0.0
    if pinf and pinf[0].get("score") is not None and best_cp is not None:
        cp, mate = _white_cp_mate(pinf[0]["score"])
        mover = "white" if before.turn == chess.WHITE else "black"
        drop = max(0.0, _wp(best_cp, best_mate, mover) - _wp(cp, mate, mover))
    sess["last_human_drop"] = drop
    if drop >= 12.0:
        sess["stats"]["punish_chances"] += 1
    board.push(m)
    sess["seq"].append(m.uci())
    sess["san_moves"].append(san)
    _record(sess, "human", san, m.uci(), {"label": _label_for(drop, drop < 0.8), "drop": round(drop, 2),
                                        "acc": round(metrics.accuracy_from_drop(drop), 2),
                                        "phase": phase_of(before)},
            elapsed, sess["clocks"][sess["human_color"]],
            sess["clocks"][sess["human_color"]] / max(sess["base"], 1), False, before)
    sess["fen"] = board.fen()
    sess["turn"] = "w" if board.turn == chess.WHITE else "b"
    sess["last_ts"] = time.time()
    _finish_if_over(sess, board)
    _save(sess)
    return sess


def clone_reply(sess, model=None):
    model = model or get_model(sess["username"])
    if sess["status"] != "playing":
        return None
    board = chess.Board(sess["fen"])
    clone_color = "b" if sess["human_color"] == "w" else "w"
    if ("w" if board.turn == chess.WHITE else "b") != clone_color:
        return None
    rng = random.Random(f"{sess['seed']}:{len(sess['seq'])}")
    clock = sess["clocks"][clone_color]
    frac = clock / max(sess["base"], 1.0)
    trouble = clock <= max(8.0, 0.08 * sess["base"])
    ctx = {"clock_frac": frac, "time_trouble": trouble, "opp_drop": sess.get("last_human_drop"),
           "family": sess["opening"].get("family"), "form_offset": sess.get("form_offset", 0.0)}
    m, info = choose_move(model, board, sess["seq"], rng, ctx, _live_mix(sess), sess["mode"])
    if m is None:
        _finish_if_over(sess, board)
        return None
    spent = _think_time(model, info.get("phase") or phase_of(board), frac, rng)
    if sess["clock_enabled"]:
        sess["clocks"][clone_color] = max(0.0, clock - spent + sess["inc"])
        if sess["clocks"][clone_color] <= 0:
            sess["status"] = "timeout"
            sess["winner"] = sess["human_color"]
    before = board.copy()
    san = board.san(m)
    board.push(m)
    sess["seq"].append(m.uci())
    sess["san_moves"].append(san)
    if info.get("features") is None:
        try:
            info["features"] = _cand_features(before, m, model)
        except Exception:
            info["features"] = {}
    if (info.get("book") or {}).get("kind") and not sess["opening"].get("family"):
        fams = model["targets"]["opening"]["families"]
        if fams:
            sess["opening"]["family"] = next(iter(fams))
    entry = _record(sess, "clone", san, m.uci(), info, spent, sess["clocks"][clone_color],
                    sess["clocks"][clone_color] / max(sess["base"], 1), trouble, before)
    sess["fen"] = board.fen()
    sess["turn"] = "w" if board.turn == chess.WHITE else "b"
    sess["last_ts"] = time.time()
    if sess["status"] == "playing":
        _finish_if_over(sess, board)
    _save(sess)
    return entry


def session_view(sess, model=None):
    model = model or get_model(sess["username"])
    out = {k: v for k, v in sess.items() if k != "seq"}
    out["fidelity"] = fidelity(sess, model)
    out["clone_color"] = "b" if sess["human_color"] == "w" else "w"
    return out


# ---------------------------------------------------------------------------
# Calibration harness
# ---------------------------------------------------------------------------
def calibrate(username, samples=40, model=None):
    model = model or get_model(username)
    analyses = load_all_analyses(username)
    positions = []
    for gid, a in analyses.items():
        uc = a["summary"]["user_color"]
        for i, p in enumerate(a.get("plies") or []):
            if p.get("color") != uc:
                continue
            try:
                b = chess.Board(a["positions"][i]["fen"])
            except Exception:
                continue
            if b.is_game_over() or len(list(b.legal_moves)) < 2:
                continue
            positions.append((b, p, [x["uci"] for x in a["plies"][:i]]))
    rng = random.Random(12345)
    rng.shuffle(positions)
    positions = positions[:max(6, min(int(samples), 120))]
    labels = {l: 0 for l in LABELS}
    acc_sum = drop_sum = 0.0
    mix = Counter()
    book_hits = 0
    per_phase = defaultdict(lambda: {"n": 0, "acc": 0.0})
    for b, p, seq in positions:
        m, info = choose_move(model, b, seq, rng, {}, None, "clone")
        if m is None:
            continue
        lab = info.get("label")
        if lab in labels:
            labels[lab] += 1
        if info.get("acc") is not None:
            acc_sum += info["acc"]
            per_phase[info.get("phase") or "middlegame"]["acc"] += info["acc"]
            per_phase[info.get("phase") or "middlegame"]["n"] += 1
        drop_sum += info.get("drop") or 0.0
        if (info.get("book") or {}).get("kind"):
            book_hits += 1
        f = info.get("features") or {}
        for k, on in (("capture", f.get("is_capture")), ("check", f.get("is_check")),
                      ("pawn", f.get("is_pawn")), ("castle", f.get("is_castle"))):
            if on:
                mix[k] += 1
    n = max(1, sum(labels.values()))
    tg = model["targets"]
    live = {"accuracy": acc_sum / n, "blunder_per_100": 100.0 * labels["blunder"] / n,
            "mistake_per_100": 100.0 * labels["mistake"] / n,
            "inaccuracy_per_100": 100.0 * labels["inaccuracy"] / n,
            "werr": 100.0 * (labels["inaccuracy"] + 2 * labels["mistake"] + 3.5 * labels["blunder"]) / n,
            "book_hit_pct": 100.0 * book_hits / n,
            "mix": {k: 100.0 * v / n for k, v in mix.items()}}
    rows = []

    def cmp(key, label, target, got, tol, unit=""):
        ok = (target is not None and abs(got - target) <= tol)
        rows.append({"key": key, "label": label, "target": target, "live": round(got, 2),
                     "delta": round(got - target, 2) if target is not None else None,
                     "tol": tol, "unit": unit, "ok": ok})
        return ok

    checks = [
        cmp("accuracy", "Accuracy", tg["accuracy"], live["accuracy"], 4.0, "%"),
        cmp("werr", "Weighted errors /100", tg["werr"], live["werr"], 3.5),
        cmp("blunder", "Blunders /100", 100.0 * tg["mix"]["blunder"], live["blunder_per_100"], 1.5),
        cmp("mistake", "Mistakes /100", 100.0 * tg["mix"]["mistake"], live["mistake_per_100"], 2.5),
    ]
    for ph, d in per_phase.items():
        if d["n"] >= 4:
            checks.append(cmp("acc_" + ph, ph.capitalize() + " accuracy",
                              tg["phase"][ph]["accuracy"], d["acc"] / d["n"], 6.0, "%"))
    passed = sum(1 for c in checks if c)
    return {"username": username, "samples": n, "rows": rows, "live": live,
            "passed": passed, "total": len(checks),
            "pass": passed >= max(1, len(checks) - 1),
            "book_hit_pct": live["book_hit_pct"], "generated_at": int(time.time())}