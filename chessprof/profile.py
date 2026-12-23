"""Deep player profiling: aggregate cached game analyses into a rich profile.

The profile is computed on demand from cached per-game analyses, so any time
window / time-class / colour slice can be re-profiled instantly without
re-running Stockfish. `skills.py` turns the aggregate statistics into a
rubric-based skill model, narrative, priorities and a training plan.
"""
from __future__ import annotations

import math
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

from . import config, fetch, filters, metrics
from .analysis import load_all_analyses


# ----------------------------------------------------------------------------
# Small numeric helpers
# ----------------------------------------------------------------------------
def mean(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def median(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def std(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    if len(xs) < 2:
        return None
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def percentile(xs, p: float) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    f = int(math.floor(k))
    c = min(f + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def rnd(x, n: int = 1):
    if x is None:
        return None
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return None
    return round(x, n)


def clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else hi if x > hi else x


def scale(x, lo, hi) -> float:
    """Map x from [lo, hi] to 0..100 (clamped)."""
    if x is None:
        return 50.0
    if hi == lo:
        return 50.0
    return clamp((x - lo) / (hi - lo) * 100.0, 0.0, 100.0)


def scale_down(x, good, bad) -> float:
    """Map x from good (100) to bad (0), clamped (good < bad)."""
    if x is None:
        return 50.0
    if bad == good:
        return 50.0
    return clamp((bad - x) / (bad - good) * 100.0, 0.0, 100.0)


def iso_date(epoch: float | None) -> str | None:
    if not epoch:
        return None
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%d")


def iso_datetime(epoch: float | None) -> str | None:
    if not epoch:
        return None
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _werr_counts(labels: dict) -> float:
    return (
        labels.get("inaccuracy", 0) * 1.0
        + labels.get("mistake", 0) * 2.0
        + labels.get("miss", 0) * 3.0
        + labels.get("blunder", 0) * 3.5
    )


def _count_labels(items: list[dict]) -> dict:
    c = Counter(it["label"] for it in items)
    return {
        "brilliant": c.get("brilliant", 0), "great": c.get("great", 0), "tricky": c.get("tricky", 0), "best": c.get("best", 0),
        "excellent": c.get("excellent", 0), "good": c.get("good", 0), "inaccuracy": c.get("inaccuracy", 0),
        "mistake": c.get("mistake", 0), "miss": c.get("miss", 0), "blunder": c.get("blunder", 0),
    }


def _rates(labels: dict, n: int) -> dict:
    if not n:
        return {k: 0.0 for k in ("inaccuracy", "mistake", "miss", "blunder", "major", "weighted", "brilliant", "great", "tricky", "best")}
    return {
        "inaccuracy": round(100.0 * labels.get("inaccuracy", 0) / n, 2),
        "mistake": round(100.0 * labels.get("mistake", 0) / n, 2),
        "miss": round(100.0 * labels.get("miss", 0) / n, 2),
        "blunder": round(100.0 * labels.get("blunder", 0) / n, 2),
        "major": round(100.0 * (labels.get("mistake", 0) + labels.get("miss", 0) + labels.get("blunder", 0)) / n, 2),
        "weighted": round(100.0 * _werr_counts(labels) / n, 2),
        "brilliant": round(100.0 * labels.get("brilliant", 0) / n, 3),
        "great": round(100.0 * labels.get("great", 0) / n, 3),
        "tricky": round(100.0 * labels.get("tricky", 0) / n, 3),
        "best": round(100.0 * labels.get("best", 0) / n, 2),
    }


def _score_result(res: str) -> float:
    return 1.0 if res == "win" else 0.5 if res == "draw" else 0.0


def _elo_expected(diff: float) -> float:
    return 1.0 / (1.0 + 10.0 ** (-diff / 400.0))


def _perf_rating(avg_opp: float | None, score_pct: float | None) -> float | None:
    if avg_opp is None or score_pct is None:
        return None
    p = clamp(score_pct / 100.0, 0.02, 0.98)
    dp = -400.0 * math.log10(1.0 / p - 1.0)
    return round(avg_opp + dp)


def _example(up: dict, note: str = "") -> dict:
    return {
        "text": f"{up['move_num']}. {up['san']} vs {up['opp_username']} ({up['time_class']}, {up['opening_family']})",
        "game_id": up["gid"], "url": up["url"], "ply": up["ply"], "san": up["san"],
        "move_num": up["move_num"], "label": up["label"], "opp_username": up["opp_username"],
        "time_class": up["time_class"], "date": up["date"], "note": note,
    }


# ----------------------------------------------------------------------------
# Enrichment
# ----------------------------------------------------------------------------
def _build_rows(selected_games: list[dict], analyses: dict[str, dict]) -> list[dict]:
    """Rich per-game rows (chronological) merging metadata + analysis summary."""
    rows: list[dict] = []
    for g in sorted(selected_games, key=lambda x: x.get("end_time") or 0):
        a = analyses.get(g["id"])
        row = {
            "id": g["id"], "url": g.get("url"), "end_time": g.get("end_time"), "start_time": g.get("start_time"),
            "date": g.get("date"), "time_class": g.get("time_class"), "time_control": g.get("time_control"),
            "base_seconds": g.get("base_seconds"), "increment_seconds": g.get("increment_seconds"),
            "rated": g.get("rated", True), "user_color": g.get("user_color"), "user_result": g.get("user_result"),
            "result": g.get("result"), "user_rating": g.get("user_rating"), "opp_rating": g.get("opp_rating"),
            "opp_username": g.get("opp_username"),
            "opp_diff": (g["user_rating"] - g["opp_rating"]) if g.get("user_rating") and g.get("opp_rating") else None,
            "eco": g.get("eco"), "opening": g.get("opening"), "opening_family": g.get("opening_family"),
            "opening_variation": g.get("opening_variation"), "termination_reason": g.get("termination_reason"),
            "ply_count": g.get("ply_count"), "analyzed": bool(a),
        }
        if a:
            sm = a["summary"]
            uc = sm["user_color"]
            plies = a["plies"]
            positions = a["positions"]
            # Recompute per-side summaries from the plies so cached analyses made
            # by older scoring code still yield correct accuracy / ACPL figures.
            us = metrics.summarize_plies(plies, uc)
            op = metrics.summarize_plies(plies, "black" if uc == "white" else "white")
            # user-perspective win probability series across all positions
            wps = []
            for pos in positions:
                wp_white = metrics.winprob_white(pos, rating=g.get("user_rating"))
                wps.append(wp_white if uc == "white" else 100.0 - wp_white)
            max_wp = max(wps) if wps else 50.0
            min_wp = min(wps) if wps else 50.0
            avg_abs_dev = mean([abs(x - 50.0) for x in wps]) or 0.0
            volatility = std(wps) or 0.0
            # Opponent errors and how the user responded.
            opp_err_plies = []
            for idx, p in enumerate(plies):
                if p["color"] != uc and (p["severity"] in ("mistake", "blunder") or p["label"] == "miss"):
                    opp_err_plies.append(idx)
            exploited = 0
            givebacks = []
            for idx in opp_err_plies:
                nxt = plies[idx + 1] if idx + 1 < len(plies) else None
                if nxt is not None and nxt["color"] == uc:
                    givebacks.append(nxt["delta_win"])
                    if nxt["delta_win"] < 6.0 or nxt["severity"] in ("best", "excellent", "good"):
                        exploited += 1
                elif nxt is None:
                    # opponent blundered at the very end: user already won or it is terminal
                    exploited += 1 if row["user_result"] == "win" else 0
            faced = len(opp_err_plies)
            # User opening plies
            user_plies = [p for p in plies if p["color"] == uc]
            user_open = [p for p in user_plies if p.get("phase") == "opening"]
            open_labels = _count_labels(user_open)
            user_eg = [p for p in user_plies if p.get("phase") == "endgame"]
            # Opening eval from the user's point of view (pawns).
            open_eval_white = sm.get("open_eval_white_pov")
            if open_eval_white is None and len(positions) > 20:
                open_eval_white = positions[20]["cp"]
            if open_eval_white is not None:
                open_eval_user = (open_eval_white if uc == "white" else -open_eval_white) / 100.0
            else:
                open_eval_user = None
            # First few user moves
            first_moves = [p["san"] for p in user_plies[:4]]
            # Endgame phase accuracy/acpl for this game
            eg_sum = metrics.summarize_plies(user_eg, uc) if user_eg else None
            # Time trouble counts for the user
            tt_moves = sum(1 for p in user_plies if (p.get("features") or {}).get("time_trouble"))
            clock_moves = sum(1 for p in user_plies if (p.get("features") or {}).get("spent") is not None)
            min_clock_frac = None
            fracs = [(p.get("features") or {}).get("clock_frac") for p in user_plies]
            fracs = [f for f in fracs if f is not None]
            if fracs:
                min_clock_frac = min(fracs)
            row.update({
                "analyzed": True,
                "user_moves": us["moves"], "opp_moves": op["moves"],
                "accuracy_user": us["accuracy"], "accuracy_opp": op["accuracy"],
                "acpl_user": us["acpl"], "acpl_opp": op["acpl"],
                "acc_std_user": us.get("acc_std"),
                "labels_user": us["labels"], "labels_opp": op["labels"],
                "w_err_user": us["weighted_errors_per_100"], "w_err_opp": op["weighted_errors_per_100"],
                "phase_accuracy_user": us.get("phase_accuracy") or {},
                "phase_accuracy_opp": op.get("phase_accuracy") or {},
                "opening_acc": sm.get("opening_acc"),
                "opening_user_moves": len(user_open),
                "opening_w_err": _rates(open_labels, len(user_open))["weighted"],
                "open_eval_user_pawns": round(open_eval_user, 2) if open_eval_user is not None else None,
                "est_rating_user": metrics.estimated_rating(us.get("accuracy"), us.get("acpl")),
                "est_rating_opp": metrics.estimated_rating(op.get("accuracy"), op.get("acpl")),
                "endgame_moves": len(user_eg),
                "endgame_acc": (us.get("phase_accuracy") or {}).get("endgame"),
                "endgame_acpl": eg_sum["acpl"] if eg_sum else None,
                "max_wp": round(max_wp, 2), "min_wp": round(min_wp, 2),
                "avg_abs_dev": round(avg_abs_dev, 2), "volatility": round(volatility, 2),
                "reached_winning": bool(max_wp >= 80.0), "reached_losing": bool(min_wp <= 20.0),
                "blown_win": bool(max_wp >= 80.0 and row["user_result"] != "win"),
                "severe_blown_win": bool(max_wp >= 90.0 and row["user_result"] != "win"),
                "comeback": bool(min_wp <= 20.0 and row["user_result"] in ("win", "draw")),
                "saved_draw": bool(min_wp <= 20.0 and row["user_result"] == "draw"),
                "opp_errors_faced": faced, "opp_errors_exploited": exploited,
                "opp_punish_rate": round(exploited / faced, 3) if faced else None,
                "giveback_after_opp_error": round(mean(givebacks), 2) if givebacks else None,
                "first_user_moves": first_moves,
                "tt_moves": tt_moves, "clock_moves": clock_moves,
                "min_clock_frac": round(min_clock_frac, 4) if min_clock_frac is not None else None,
                "deep_positions": sm.get("deep_positions"), "total_positions": sm.get("total_positions"),
            })
        rows.append(row)
    return rows


def _build_ups(rows: list[dict], analyses: dict[str, dict]) -> list[dict]:
    ups: list[dict] = []
    for row in rows:
        a = analyses.get(row["id"])
        if not a:
            continue
        uc = row["user_color"]
        for pl in a["plies"]:
            if pl["color"] != uc or not pl.get("features"):
                continue
            f = pl["features"]
            ups.append({
                "gid": row["id"], "ply": pl["ply"], "move_num": pl["move_num"], "san": pl["san"], "uci": pl["uci"],
                "label": pl["label"], "severity": pl["severity"], "acc": pl["acc"], "delta_win": pl["delta_win"],
                "cp_loss": pl["cp_loss"], "win_before": pl["win_before"], "win_after": pl["win_after"],
                "phase": pl["phase"], "tags": pl.get("tags") or [], "themes": pl.get("themes") or [],
                "missed_win": bool(pl.get("missed_win")), "missed_mate": bool(pl.get("missed_mate")),
                "best_san": pl.get("best_san"), "best_uci": pl.get("best_uci"),
                "played_is_best": bool(pl.get("played_is_best")),
                "refute_san": pl.get("refute_san"), "refute_tags": pl.get("refute_tags") or [],
                "brilliant": bool(pl.get("brilliant")), "great": bool(pl.get("great")), "tricky": bool(pl.get("tricky")),
                "sacrifice": bool(pl.get("sacrifice")), "only_move": bool(pl.get("only_move")),
                "f": f, "color": uc, "url": row["url"], "date": row["date"], "end_time": row["end_time"],
                "opp_username": row["opp_username"], "opp_rating": row["opp_rating"],
                "user_rating": row["user_rating"], "opp_diff": row["opp_diff"],
                "time_class": row["time_class"], "user_result": row["user_result"],
                "termination_reason": row["termination_reason"],
                "opening": row["opening"], "opening_family": row["opening_family"], "eco": row["eco"],
                "game_accuracy": row["accuracy_user"], "opp_moves": row.get("opp_moves"),
            })
    return ups


# ----------------------------------------------------------------------------
# Quality
# ----------------------------------------------------------------------------
def _bucket_time_spent(t):
    if t is None:
        return None
    if t < 0.5:
        return "< 0.5s"
    if t < 1.5:
        return "0.5-1.5s"
    if t < 4:
        return "1.5-4s"
    if t < 10:
        return "4-10s"
    if t < 25:
        return "10-25s"
    return "25s+"


_TIME_BUCKETS = ["< 0.5s", "0.5-1.5s", "1.5-4s", "4-10s", "10-25s", "25s+"]
_CLOCK_BUCKETS = [("0-5%", 0.0, 0.05), ("5-10%", 0.05, 0.10), ("10-20%", 0.10, 0.20), ("20-40%", 0.20, 0.40), ("40-70%", 0.40, 0.70), ("70-100%", 0.70, 1.01)]
_STATE_BUCKETS = [("winning", 80.0, 101.0), ("better", 60.0, 80.0), ("balanced", 40.0, 60.0), ("worse", 20.0, 40.0), ("losing", -1.0, 20.0)]
_MOVE_NUM_BUCKETS = [("1-10", 1, 10), ("11-20", 11, 20), ("21-30", 21, 30), ("31-40", 31, 40), ("41-60", 41, 60), ("61+", 61, 10**6)]


def _group_stats(items: list[dict]) -> dict:
    n = len(items)
    if not n:
        return {"moves": 0, "accuracy": None, "acpl": None, "weighted_per_100": 0.0, "blunder_per_100": 0.0, "error_count": 0, "labels": {}}
    labels = _count_labels(items)
    return {
        "moves": n,
        "accuracy": round(mean([x["acc"] for x in items]), 2),
        "acpl": round(mean([x["cp_loss"] for x in items]), 1),
        "weighted_per_100": _rates(labels, n)["weighted"],
        "blunder_per_100": _rates(labels, n)["blunder"],
        "error_count": labels["inaccuracy"] + labels["mistake"] + labels["miss"] + labels["blunder"],
        "labels": labels,
    }


def _aggregate_quality(ups: list[dict], rows: list[dict], analyses: dict[str, dict]) -> dict:
    n = len(ups)
    labels = _count_labels(ups)
    rates = _rates(labels, n)
    analyzed_rows = [r for r in rows if r.get("analyzed")]
    accs_game = [r["accuracy_user"] for r in analyzed_rows if r.get("accuracy_user") is not None]
    # Opponent totals
    opp_labels: Counter = Counter()
    opp_moves = 0
    opp_acc_sum = 0.0
    opp_acc_w = 0
    opp_cpl: list[float] = []
    for r in analyzed_rows:
        for k, v in (r.get("labels_opp") or {}).items():
            opp_labels[k] += v
        opp_moves += r.get("opp_moves") or 0
        if r.get("accuracy_opp") is not None and r.get("opp_moves"):
            opp_acc_sum += r["accuracy_opp"] * r["opp_moves"]
            opp_acc_w += r["opp_moves"]
        if r.get("acpl_opp") is not None and r.get("opp_moves"):
            opp_cpl.append(r["acpl_opp"])
    opp_labels_d = {k: opp_labels.get(k, 0) for k in ("brilliant", "great", "tricky", "best", "excellent", "good", "inaccuracy", "mistake", "miss", "blunder")}
    by_phase = {}
    for ph in ("opening", "middlegame", "endgame"):
        items = [u for u in ups if u["phase"] == ph]
        g = _group_stats(items)
        g["share"] = round(100.0 * len(items) / n, 1) if n else 0.0
        by_phase[ph] = g
    errors_phase = {}
    for ph in ("opening", "middlegame", "endgame"):
        items = [u for u in ups if u["phase"] == ph and u["label"] in ("inaccuracy", "mistake", "miss", "blunder")]
        errors_phase[ph] = {
            "count": len(items),
            "share_of_errors": round(100.0 * len(items) / max(1, labels["inaccuracy"] + labels["mistake"] + labels["miss"] + labels["blunder"]), 1),
            "blunders": sum(1 for x in items if x["label"] == "blunder"),
            "weighted_per_100": round(100.0 * _werr_counts(_count_labels(items)) / max(1, by_phase[ph]["moves"]), 2),
        }
    by_move_bucket = []
    for name, lo, hi in _MOVE_NUM_BUCKETS:
        items = [u for u in ups if lo <= u["move_num"] <= hi]
        g = _group_stats(items)
        g["bucket"] = name
        by_move_bucket.append(g)
    # Piece moved
    by_piece = []
    piece_total = Counter(u["f"].get("moved_piece") for u in ups)
    for piece, cnt in piece_total.most_common():
        items = [u for u in ups if u["f"].get("moved_piece") == piece]
        g = _group_stats(items)
        g["piece"] = piece
        g["share"] = round(100.0 * cnt / n, 1) if n else 0.0
        by_piece.append(g)
    # Time spent buckets
    by_time_spent = []
    for bname in _TIME_BUCKETS:
        items = [u for u in ups if _bucket_time_spent(u["f"].get("spent")) == bname]
        g = _group_stats(items)
        g["bucket"] = bname
        g["share"] = round(100.0 * len(items) / max(1, sum(1 for u in ups if u["f"].get("spent") is not None)), 1) if any(u["f"].get("spent") is not None for u in ups) else 0.0
        by_time_spent.append(g)
    # Clock fraction buckets
    by_clock = []
    for bname, lo, hi in _CLOCK_BUCKETS:
        items = [u for u in ups if u["f"].get("clock_frac") is not None and lo <= u["f"]["clock_frac"] < hi]
        g = _group_stats(items)
        g["bucket"] = bname
        by_clock.append(g)
    # Time pressure
    tt = [u for u in ups if u["f"].get("time_trouble")]
    nt = [u for u in ups if u["f"].get("spent") is not None and not u["f"].get("time_trouble")]
    time_pressure = {
        "trouble": _group_stats(tt), "normal": _group_stats(nt),
        "trouble_share": round(100.0 * len(tt) / max(1, len(tt) + len(nt)), 1) if (tt or nt) else 0.0,
    }
    if time_pressure["trouble"]["accuracy"] is not None and time_pressure["normal"]["accuracy"] is not None:
        time_pressure["accuracy_delta"] = round(time_pressure["trouble"]["accuracy"] - time_pressure["normal"]["accuracy"], 2)
        time_pressure["error_delta"] = round(time_pressure["trouble"]["weighted_per_100"] - time_pressure["normal"]["weighted_per_100"], 2)
    else:
        time_pressure["accuracy_delta"] = None
        time_pressure["error_delta"] = None
    # Position state (win probability before the move)
    by_state = {}
    for name, lo, hi in _STATE_BUCKETS:
        items = [u for u in ups if lo <= u["win_before"] < hi]
        by_state[name] = _group_stats(items)
        by_state[name]["share"] = round(100.0 * len(items) / n, 1) if n else 0.0
    # Material state
    def _mat_bucket(d):
        if d >= 3:
            return "up 3+"
        if d >= 1:
            return "up 1-2"
        if d == 0:
            return "even"
        if d >= -2:
            return "down 1-2"
        return "down 3+"
    by_material = []
    for name in ("up 3+", "up 1-2", "even", "down 1-2", "down 3+"):
        items = [u for u in ups if _mat_bucket(u["f"].get("material_diff", 0)) == name]
        g = _group_stats(items)
        g["bucket"] = name
        by_material.append(g)
    # Quiet vs forcing (tactical flags)
    quiet = [u for u in ups if not u["f"].get("tactical_motif") and not u["f"].get("is_check") and not u["f"].get("is_capture")]
    forcing = [u for u in ups if u["f"].get("tactical_motif") or u["f"].get("is_check")]
    # Accuracy from per-game numbers
    acc_pooled = round(mean([u["acc"] for u in ups]), 2) if ups else None
    acpl_pooled = round(mean([u["cp_loss"] for u in ups]), 1) if ups else None
    acc_dist = {}
    if accs_game:
        acc_dist = {
            "min": round(min(accs_game), 2), "p10": round(percentile(accs_game, 0.10), 2),
            "p25": round(percentile(accs_game, 0.25), 2), "median": round(percentile(accs_game, 0.5), 2),
            "p75": round(percentile(accs_game, 0.75), 2), "p90": round(percentile(accs_game, 0.90), 2),
            "max": round(max(accs_game), 2), "mean": round(mean(accs_game), 2), "std": round(std(accs_game), 2) if std(accs_game) is not None else None,
        }
    opp_acc_pooled = round(opp_acc_sum / opp_acc_w, 2) if opp_acc_w else None
    return {
        "moves": n, "games_analyzed": len(analyzed_rows),
        "accuracy": acc_pooled, "acpl": acpl_pooled,
        "accuracy_per_game_mean": round(mean(accs_game), 2) if accs_game else None,
        "accuracy_distribution": acc_dist,
        "opp_accuracy": opp_acc_pooled,
        "opp_acpl": round(mean(opp_cpl), 1) if opp_cpl else None,
        "est_rating": metrics.estimated_rating(acc_pooled, acpl_pooled),
        "est_rating_opp": metrics.estimated_rating(opp_acc_pooled, round(mean(opp_cpl), 1) if opp_cpl else None),
        "opp_moves": opp_moves, "opp_labels": opp_labels_d,
        "opp_rates": _rates(opp_labels_d, opp_moves),
        "labels": labels, "rates": rates,
        "by_phase": by_phase, "errors_by_phase": errors_phase,
        "by_move_bucket": by_move_bucket, "by_piece": by_piece,
        "by_time_spent": by_time_spent, "by_clock": by_clock, "time_pressure": time_pressure,
        "by_state": by_state, "by_material": by_material,
        "quiet": _group_stats(quiet), "forcing": _group_stats(forcing),
        "first_move_share": round(100.0 * sum(1 for u in ups if u["move_num"] == 1 and u["color"] == "white") / max(1, sum(1 for r in rows if r.get("analyzed") and r.get("user_color") == "white")), 1),
    }


# ----------------------------------------------------------------------------
# Tactics
# ----------------------------------------------------------------------------
_TACTICAL_THEMES_PREFIX = ("Allowed", "Missed", "Left", "Lost", "Back-rank", "Smothered")


def _pv_san(fen: str, pv: list[str], max_plies: int = 8) -> list[str]:
    """Convert a UCI PV into SAN for readable display."""
    try:
        import chess
        b = chess.Board(fen)
        out = []
        for u in (pv or [])[:max_plies]:
            mv = chess.Move.from_uci(u)
            if mv not in b.legal_moves:
                break
            out.append(b.san(mv))
            b.push(mv)
        return out
    except Exception:
        return []


def _aggregate_tactics(ups: list[dict], rows: list[dict], analyses: dict[str, dict], quality: dict) -> dict:
    n = len(ups)
    theme_map: dict[str, dict] = {}
    for u in ups:
        for th in u["themes"]:
            if th not in theme_map:
                theme_map[th] = {"theme": th, "count": 0, "loss_win": 0.0, "examples": []}
            tm = theme_map[th]
            tm["count"] += 1
            tm["loss_win"] += max(0.0, u["delta_win"])
            if len(tm["examples"]) < 3 and u["label"] in ("blunder", "mistake", "miss", "inaccuracy"):
                tm["examples"].append(_example(u, note=f"{u['move_num']}. {u['san']} (best {u['best_san']}) - lost {u['delta_win']:.0f}% win prob"))
    themes = sorted(theme_map.values(), key=lambda x: (-x["count"], -x["loss_win"]))
    for tm in themes:
        tm["avg_loss_win"] = round(tm["loss_win"] / tm["count"], 1) if tm["count"] else 0.0
        tm["loss_win"] = round(tm["loss_win"], 1)
        tm["per_100"] = round(100.0 * tm["count"] / n, 2) if n else 0.0

    errs = [u for u in ups if u["label"] in ("inaccuracy", "mistake", "miss", "blunder")]
    major = [u for u in errs if u["label"] in ("mistake", "miss", "blunder")]
    tactical_errors = [u for u in errs if u["themes"] and not all(
        t in ("Minor inaccuracy", "Quiet blunder / miscalculation", "Positional or calculation mistake", "Missed win conversion") for t in u["themes"]
    )]
    quiet_only = [u for u in errs if not (u["themes"] and not all(
        t in ("Minor inaccuracy", "Quiet blunder / miscalculation", "Positional or calculation mistake", "Missed win conversion") for t in u["themes"]
    ))]

    def _err_example(u: dict, note: str = "") -> dict:
        return _example(u, note or f"played {u['san']}, best was {u['best_san']} ({u['label']}, -{u['delta_win']:.1f}% win prob)")

    blunder_gallery = []
    for u in sorted(major, key=lambda x: -x["delta_win"])[:18]:
        pos = analyses[u["gid"]]["positions"]
        fen_before = pos[u["ply"] - 1]["fen"]
        lines = pos[u["ply"] - 1].get("lines") or []
        pv = lines[0]["pv"] if lines else []
        blunder_gallery.append({
            "game_id": u["gid"], "url": u["url"], "ply": u["ply"], "move_num": u["move_num"],
            "san": u["san"], "uci": u["uci"], "best_san": u["best_san"], "best_uci": u["best_uci"],
            "pv": pv[:6], "pv_san": _pv_san(fen_before, pv[:6]), "fen_before": fen_before, "user_color": u["color"],
            "label": u["label"], "severity": u["severity"], "phase": u["phase"],
            "delta_win": u["delta_win"], "cp_loss": u["cp_loss"], "win_before": u["win_before"], "win_after": u["win_after"],
            "themes": u["themes"], "tags": u["tags"], "refute_san": u["refute_san"],
            "missed_win": u["missed_win"], "missed_mate": u["missed_mate"],
            "opp_username": u["opp_username"], "opp_rating": u["opp_rating"], "user_rating": u["user_rating"],
            "opening_family": u["opening_family"], "opening": u["opening"], "time_class": u["time_class"],
            "date": u["date"], "user_result": u["user_result"],
        })

    # Practice puzzles: the user's own errors, hardest/biggest first.
    practice = []
    seen_pos = set()
    for u in sorted([x for x in ups if x["label"] in ("blunder", "mistake", "miss") and x["best_uci"] and x["best_uci"] != x["uci"]],
                    key=lambda x: -x["delta_win"]):
        key = (u["gid"], u["ply"])
        if key in seen_pos:
            continue
        seen_pos.add(key)
        a = analyses[u["gid"]]
        pos = a["positions"]
        lines = pos[u["ply"] - 1].get("lines") or []
        practice.append({
            "id": f"{u['gid']}:{u['ply']}", "game_id": u["gid"], "url": u["url"], "ply": u["ply"],
            "move_num": u["move_num"], "fen": pos[u["ply"] - 1]["fen"], "user_color": u["color"],
            "best_uci": u["best_uci"], "best_san": u["best_san"], "pv": (lines[0]["pv"] if lines else [])[:6],
            "pv_san": _pv_san(pos[u["ply"] - 1]["fen"], (lines[0]["pv"] if lines else [])[:6]),
            "played_san": u["san"], "played_uci": u["uci"], "label": u["label"], "severity": u["severity"],
            "themes": u["themes"], "tags": u["tags"], "delta_win": u["delta_win"],
            "win_before": u["win_before"], "win_after": u["win_after"],
            "opp_username": u["opp_username"], "opp_rating": u["opp_rating"],
            "opening_family": u["opening_family"], "time_class": u["time_class"], "date": u["date"],
            "user_result": u["user_result"], "phase": u["phase"],
            "is_miss": bool(u["missed_win"] or u["missed_mate"]), "is_brilliant": False,
        })

    great_moves = []
    for u in [x for x in ups if x["label"] in ("great", "brilliant")]:
        great_moves.append({
            "kind": u["label"], "game_id": u["gid"], "url": u["url"], "ply": u["ply"], "move_num": u["move_num"],
            "san": u["san"], "uci": u["uci"], "tags": u["tags"], "phase": u["phase"],
            "win_before": u["win_before"], "win_after": u["win_after"], "delta_win": u["delta_win"],
            "opp_username": u["opp_username"], "opp_rating": u["opp_rating"], "opening_family": u["opening_family"],
            "time_class": u["time_class"], "date": u["date"], "user_result": u["user_result"],
            "review": f"{u['move_num']}. {u['san']}" + (f" - {', '.join(u['tags'])}" if u["tags"] else ""),
        })
    great_moves.sort(key=lambda x: (0 if x["kind"] == "brilliant" else 1, -x["win_before"]))

    missed_wins = [u for u in ups if u["missed_win"]]
    missed_mates = [u for u in ups if u["missed_mate"]]

    # Opponent errors and punishment
    faced = sum(r.get("opp_errors_faced") or 0 for r in rows if r.get("analyzed"))
    exploited = sum(r.get("opp_errors_exploited") or 0 for r in rows if r.get("analyzed"))
    opp_blunders = sum((r.get("labels_opp") or {}).get("blunder", 0) for r in rows if r.get("analyzed"))
    opp_mistakes = sum((r.get("labels_opp") or {}).get("mistake", 0) + (r.get("labels_opp") or {}).get("miss", 0) for r in rows if r.get("analyzed"))

    # Free material capture rate (for opportunism)
    free_caps = sum(1 for u in ups if "Hanging piece" in u["tags"] or "Winning capture" in u["tags"])
    sacrifices = [u for u in ups if u["sacrifice"]]
    sound_sacs = [u for u in sacrifices if u["label"] in ("brilliant", "great", "best", "excellent")]

    return {
        "themes": themes,
        "error_count": len(errs), "major_error_count": len(major),
        "tactical_error_count": len(tactical_errors), "quiet_error_count": len(quiet_only),
        "tactical_error_share": round(100.0 * len(tactical_errors) / max(1, len(errs)), 1),
        "quiet_error_share": round(100.0 * len(quiet_only) / max(1, len(errs)), 1),
        "blunder_gallery": blunder_gallery,
        "practice": practice,
        "great_moves": great_moves[:24],
        "brilliant_count": quality["labels"]["brilliant"], "great_count": quality["labels"]["great"], "tricky_count": quality["labels"].get("tricky", 0),
        "missed_wins_count": len(missed_wins), "missed_mates_count": len(missed_mates),
        "missed_win_examples": [_err_example(u) for u in sorted(missed_wins + missed_mates, key=lambda x: -x["delta_win"])[:8]],
        "opp_errors_faced": faced, "opp_errors_exploited": exploited,
        "opp_punish_rate": round(exploited / faced, 3) if faced else None,
        "opp_blunders": opp_blunders, "opp_mistakes": opp_mistakes,
        "free_capture_count": free_caps, "free_capture_rate": round(100.0 * free_caps / n, 2) if n else 0.0,
        "sacrifices_count": len(sacrifices), "sound_sacrifices": len(sound_sacs),
        "sacrifice_rate": round(100.0 * len(sacrifices) / n, 2) if n else 0.0,
        "sound_sacrifice_rate": round(100.0 * len(sound_sacs) / n, 2) if n else 0.0,
        "hanging_errors": sum(1 for u in errs if any("hanging" in t.lower() for t in u["themes"])),
        "back_rank_errors": sum(1 for u in errs if any("back-rank" in t.lower() or "checkmate" in t.lower() for t in u["themes"])),
    }


# ----------------------------------------------------------------------------
# Openings
# ----------------------------------------------------------------------------
def _aggregate_openings(ups: list[dict], rows: list[dict]) -> dict:
    analyzed = [r for r in rows if r.get("analyzed")]
    fam: dict[tuple, dict] = {}
    for r in analyzed:
        key = (r.get("opening_family") or "Unknown", r.get("user_color") or "white")
        d = fam.setdefault(key, {
            "family": key[0], "color": key[1], "games": 0, "wins": 0, "draws": 0, "losses": 0,
            "score": 0.0, "acc_sum": 0.0, "acc_w": 0, "open_acc_sum": 0.0, "open_acc_n": 0,
            "open_w_err": [], "open_eval": [], "variations": Counter(), "examples": [], "game_ids": [],
            "blunders_opening": 0, "open_moves": 0,
        })
        d["games"] += 1
        if r["user_result"] == "win":
            d["wins"] += 1
        elif r["user_result"] == "draw":
            d["draws"] += 1
        else:
            d["losses"] += 1
        d["score"] += _score_result(r["user_result"])
        if r.get("accuracy_user") is not None and r.get("user_moves"):
            d["acc_sum"] += r["accuracy_user"] * r["user_moves"]
            d["acc_w"] += r["user_moves"]
        if r.get("opening_acc") is not None and r.get("opening_user_moves"):
            d["open_acc_sum"] += r["opening_acc"] * r["opening_user_moves"]
            d["open_acc_n"] += r["opening_user_moves"]
        if r.get("opening_user_moves"):
            d["open_w_err"].append(r["opening_w_err"])
            d["open_moves"] += r["opening_user_moves"]
        if r.get("open_eval_user_pawns") is not None:
            d["open_eval"].append(r["open_eval_user_pawns"])
        d["variations"][r.get("opening_variation") or r.get("opening") or "Unknown"] += 1
        d["game_ids"].append(r["id"])
        if len(d["examples"]) < 3:
            d["examples"].append({
                "game_id": r["id"], "url": r["url"], "result": r["user_result"],
                "accuracy": r["accuracy_user"], "opp_username": r["opp_username"],
                "opp_rating": r["opp_rating"], "date": r["date"], "time_class": r["time_class"],
                "opening": r["opening"], "ply_count": r["ply_count"],
            })
    overall_acc = mean([r["accuracy_user"] for r in analyzed if r.get("accuracy_user") is not None])
    families = []
    for (family, color), d in fam.items():
        games = d["games"]
        score_pct = 100.0 * d["score"] / games if games else None
        shrunk = 100.0 * (d["score"] + 2.0) / (games + 4.0)  # prior 50% over 4 pseudo-games
        acc = d["acc_sum"] / d["acc_w"] if d["acc_w"] else None
        open_acc = d["open_acc_sum"] / d["open_acc_n"] if d["open_acc_n"] else None
        open_w = mean(d["open_w_err"])
        open_eval = mean(d["open_eval"])
        confidence = round(min(1.0, games / 6.0), 2)
        verdict = "Small sample"
        reason = ""
        if games >= 3 and shrunk >= 57.0 and (open_acc is None or overall_acc is None or open_acc >= overall_acc - 4.0):
            verdict = "Strength"
            reason = f"Solid {score_pct:.0f}% score across {games} games"
        elif games >= 2 and (shrunk <= 43.0 or (open_acc is not None and overall_acc is not None and open_acc <= overall_acc - 9.0)):
            verdict = "Leak"
            reason = f"Only {score_pct:.0f}% score" + (f" and {open_acc:.0f}% opening accuracy" if open_acc is not None else "")
        elif games >= 2:
            verdict = "Neutral"
            reason = f"{score_pct:.0f}% score across {games} games"
        else:
            reason = "Needs more games to judge"
        families.append({
            "family": family, "color": color, "games": games,
            "wins": d["wins"], "draws": d["draws"], "losses": d["losses"],
            "score_pct": round(score_pct, 1) if score_pct is not None else None,
            "score_shrunk": round(shrunk, 1),
            "accuracy": round(acc, 2) if acc is not None else None,
            "opening_accuracy": round(open_acc, 2) if open_acc is not None else None,
            "opening_w_err": round(open_w, 2) if open_w is not None else None,
            "open_eval_user_pawns": round(open_eval, 2) if open_eval is not None else None,
            "confidence": confidence, "verdict": verdict, "reason": reason,
            "top_variations": [{"name": k, "games": v} for k, v in d["variations"].most_common(3)],
            "examples": d["examples"],
        })
    families.sort(key=lambda x: (-x["games"], x["family"]))
    leaks = sorted([f for f in families if f["verdict"] == "Leak"], key=lambda x: (-x["games"], x["score_shrunk"]))
    strengths = sorted([f for f in families if f["verdict"] == "Strength"], key=lambda x: (-x["score_shrunk"], -x["games"]))

    # First moves as White, replies as Black
    def _first_move_table(color: str) -> list[dict]:
        groups: dict[str, dict] = {}
        for r in analyzed:
            if r.get("user_color") != color or not r.get("first_user_moves"):
                continue
            mv = r["first_user_moves"][0] if color == "white" else r["first_user_moves"][0]
            if color == "black":
                opp_first = None
                # store the response as "vs <white first move>" is not available in rows; use response move
                label = mv
            else:
                label = mv
            g = groups.setdefault(label, {"move": label, "games": 0, "wins": 0, "draws": 0, "losses": 0, "score": 0.0, "acc": [], "eval": []})
            g["games"] += 1
            g["wins" if r["user_result"] == "win" else "draws" if r["user_result"] == "draw" else "losses"] += 1
            g["score"] += _score_result(r["user_result"])
            if r.get("accuracy_user") is not None:
                g["acc"].append(r["accuracy_user"])
            if r.get("open_eval_user_pawns") is not None:
                g["eval"].append(r["open_eval_user_pawns"])
        out = []
        for g in sorted(groups.values(), key=lambda x: -x["games"]):
            out.append({
                "move": g["move"], "games": g["games"], "wins": g["wins"], "draws": g["draws"], "losses": g["losses"],
                "score_pct": round(100.0 * g["score"] / g["games"], 1),
                "accuracy": round(mean(g["acc"]), 2) if g["acc"] else None,
                "eval_after_opening": round(mean(g["eval"]), 2) if g["eval"] else None,
            })
        return out

    by_move_num = []
    for m in range(1, 13):
        items = [u for u in ups if u["move_num"] == m and u["phase"] == "opening"]
        if not items:
            items = [u for u in ups if u["move_num"] == m]
        g = _group_stats(items)
        g["move_num"] = m
        by_move_num.append(g)

    # Repertoire breadth
    all_fams = [f for f in families]
    unique_families = len({f["family"] for f in all_fams})
    unique_variations = len({v["name"] for f in all_fams for v in f["top_variations"]})
    unique_eco = len({r["eco"] for r in analyzed if r.get("eco")})
    family_games = Counter()
    for r in analyzed:
        family_games[r.get("opening_family") or "Unknown"] += 1
    total_g = sum(family_games.values()) or 1
    entropy = -sum((c / total_g) * math.log2(c / total_g) for c in family_games.values()) if family_games else 0.0
    max_entropy = math.log2(max(2, len(family_games)))
    top_family, top_count = (family_games.most_common(1)[0] if family_games else (None, 0))
    normalized_entropy = entropy / max_entropy if max_entropy else 0.0

    return {
        "families": families, "leaks": leaks, "strengths": strengths,
        "white_first_moves": _first_move_table("white"),
        "black_responses": _first_move_table("black"),
        "accuracy_by_move": by_move_num,
        "breadth": {
            "unique_families": unique_families, "unique_variations": unique_variations,
            "unique_eco": unique_eco, "top_family": top_family,
            "top_family_share": round(100.0 * top_count / total_g, 1) if total_g else 0.0,
            "entropy_bits": round(entropy, 2), "entropy_normalized": round(normalized_entropy, 2),
        },
    }


# ----------------------------------------------------------------------------
# Endgames
# ----------------------------------------------------------------------------
def _aggregate_endgames(ups: list[dict], rows: list[dict]) -> dict:
    eg = [u for u in ups if u["phase"] == "endgame"]
    non_eg = [u for u in ups if u["phase"] != "endgame"]
    overall = _group_stats(eg)
    overall["share"] = round(100.0 * len(eg) / max(1, len(ups)), 1)
    types = []
    counts = Counter(u["f"].get("endgame_type") or "Endgame" for u in eg)
    for t, c in counts.most_common():
        items = [u for u in eg if (u["f"].get("endgame_type") or "Endgame") == t]
        g = _group_stats(items)
        g["type"] = t
        g["share"] = round(100.0 * c / max(1, len(eg)), 1)
        types.append(g)
    eg_rows = [r for r in rows if r.get("analyzed") and (r.get("endgame_moves") or 0) > 0]
    eg_score = sum(_score_result(r["user_result"]) for r in eg_rows)
    eg_games = {
        "games": len(eg_rows), "wins": sum(1 for r in eg_rows if r["user_result"] == "win"),
        "draws": sum(1 for r in eg_rows if r["user_result"] == "draw"),
        "losses": sum(1 for r in eg_rows if r["user_result"] == "loss"),
        "score_pct": round(100.0 * eg_score / len(eg_rows), 1) if eg_rows else None,
        "accuracy": round(mean([r["endgame_acc"] for r in eg_rows if r.get("endgame_acc") is not None]), 2) if any(r.get("endgame_acc") is not None for r in eg_rows) else None,
    }
    conv_end = [r for r in eg_rows if r.get("reached_winning")]
    eg_conversion = {
        "reached_winning": len(conv_end),
        "converted": sum(1 for r in conv_end if r["user_result"] == "win"),
        "rate": round(sum(1 for r in conv_end if r["user_result"] == "win") / len(conv_end), 3) if conv_end else None,
    }
    long_games = [r for r in rows if r.get("analyzed") and (r.get("ply_count") or 0) >= 60]
    return {
        "overall": overall, "non_endgame": _group_stats(non_eg), "types": types,
        "games": eg_games, "conversion": eg_conversion,
        "long_games": {
            "games": len(long_games),
            "score_pct": round(100.0 * mean([_score_result(r["user_result"]) for r in long_games]), 1) if long_games else None,
            "accuracy": round(mean([r["accuracy_user"] for r in long_games if r.get("accuracy_user") is not None]), 2) if long_games else None,
        },
        "accuracy_delta_vs_rest": round(overall["accuracy"] - _group_stats(non_eg)["accuracy"], 2) if overall["accuracy"] is not None and non_eg else None,
    }


# ----------------------------------------------------------------------------
# Conversion
# ----------------------------------------------------------------------------
def _aggregate_conversion(rows: list[dict]) -> dict:
    an = [r for r in rows if r.get("analyzed")]
    rw = [r for r in an if r.get("reached_winning")]
    rl = [r for r in an if r.get("reached_losing")]
    won = [r for r in rw if r["user_result"] == "win"]
    blown = [r for r in rw if r["user_result"] != "win"]
    saved = [r for r in rl if r["user_result"] in ("win", "draw")]
    comebacks = [r for r in rl if r["user_result"] == "win"]

    def _conv_ex(r: dict, extra=None) -> dict:
        d = {
            "game_id": r["id"], "url": r["url"], "opp_username": r["opp_username"], "opp_rating": r["opp_rating"],
            "user_color": r["user_color"], "user_result": r["user_result"], "opening_family": r["opening_family"],
            "opening": r["opening"], "time_class": r["time_class"], "date": r["date"],
            "max_wp": r["max_wp"], "min_wp": r["min_wp"], "accuracy": r["accuracy_user"],
            "ply_count": r["ply_count"], "termination_reason": r["termination_reason"],
        }
        if extra:
            d.update(extra)
        return d

    points_dropped = round(sum(1.0 - _score_result(r["user_result"]) for r in rw), 1)
    points_gained = round(sum(_score_result(r["user_result"]) for r in rl), 1)
    won_conv = [r for r in an if r["user_result"] == "win"]
    close_games = [r for r in an if (r.get("avg_abs_dev") or 0) <= 8.0]
    decisive_games = [r for r in an if (r.get("avg_abs_dev") or 0) > 8.0]
    return {
        "games_analyzed": len(an),
        "reached_winning": len(rw), "converted": len(won), "conversion_rate": round(len(won) / len(rw), 3) if rw else None,
        "blown_wins": len(blown), "blown_win_rate": round(len(blown) / len(rw), 3) if rw else None,
        "severe_blown_wins": sum(1 for r in an if r.get("severe_blown_win")),
        "points_dropped_from_winning": points_dropped,
        "reached_losing": len(rl), "saved": len(saved), "save_rate": round(len(saved) / len(rl), 3) if rl else None,
        "draws_from_losing": sum(1 for r in rl if r["user_result"] == "draw"),
        "comebacks": len(comebacks), "comeback_rate": round(len(comebacks) / len(rl), 3) if rl else None,
        "points_gained_from_losing": points_gained,
        "blown_win_examples": [_conv_ex(r) for r in sorted(blown, key=lambda x: (-x["max_wp"], -x["min_wp"]))[:8]],
        "comeback_examples": [_conv_ex(r) for r in sorted(comebacks, key=lambda x: (x["min_wp"], -x["max_wp"]))[:6]],
        "close_games": {
            "games": len(close_games),
            "score_pct": round(100.0 * mean([_score_result(r["user_result"]) for r in close_games]), 1) if close_games else None,
            "accuracy": round(mean([r["accuracy_user"] for r in close_games if r.get("accuracy_user") is not None]), 2) if close_games else None,
        },
        "decisive_games": {
            "games": len(decisive_games),
            "score_pct": round(100.0 * mean([_score_result(r["user_result"]) for r in decisive_games]), 1) if decisive_games else None,
            "accuracy": round(mean([r["accuracy_user"] for r in decisive_games if r.get("accuracy_user") is not None]), 2) if decisive_games else None,
        },
    }


# ----------------------------------------------------------------------------
# Time
# ----------------------------------------------------------------------------
def _aggregate_time(ups: list[dict], rows: list[dict], quality: dict) -> dict:
    an = [r for r in rows if r.get("analyzed")]
    with_clock = [u for u in ups if u["f"].get("spent") is not None]
    has_time = len(with_clock) > 0
    if not has_time:
        return {
            "available": False, "summary": "No clock annotations were available for these games.",
            "think": {}, "by_phase": [], "by_time_spent": [], "by_clock": [], "time_pressure": quality["time_pressure"],
            "timeout": {}, "instant": _group_stats([]), "pace": {}, "clock_moves": 0,
        }
    spent_all = [u["f"]["spent"] for u in with_clock]
    best_spent = [u["f"]["spent"] for u in with_clock if u["label"] in ("best", "excellent", "good")]
    err_spent = [u["f"]["spent"] for u in with_clock if u["label"] in ("inaccuracy", "mistake", "miss", "blunder")]
    by_phase = []
    for ph in ("opening", "middlegame", "endgame"):
        items = [u for u in with_clock if u["phase"] == ph]
        by_phase.append({
            "phase": ph, "moves": len(items),
            "avg_spent": round(mean([u["f"]["spent"] for u in items]), 2) if items else None,
            "median_spent": round(median([u["f"]["spent"] for u in items]), 2) if items else None,
            "accuracy": round(mean([u["acc"] for u in items]), 2) if items else None,
        })
    instant = [u for u in with_clock if u["f"]["spent"] <= 0.5]
    fast = [u for u in with_clock if u["f"]["spent"] <= 1.5]
    slow = [u for u in with_clock if u["f"]["spent"] >= 10.0]
    # Timeout / flag results
    clock_losses = [r for r in rows if r["user_result"] == "loss" and r.get("termination_reason") == "timeout"]
    clock_wins = [r for r in rows if r["user_result"] == "win" and r.get("termination_reason") == "timeout"]
    total_losses = sum(1 for r in rows if r["user_result"] == "loss")
    total_wins = sum(1 for r in rows if r["user_result"] == "win")
    flag_games = [r for r in an if r.get("min_clock_frac") is not None and r["min_clock_frac"] <= 0.10]
    # Pace: moves per minute from start/end timestamps when sensible.
    mpm = []
    for r in an:
        st, et = r.get("start_time"), r.get("end_time")
        if st and et and et > st and (et - st) < 4 * 3600 and r.get("user_moves"):
            mpm.append((et - st) / 60.0)
    spent_by_timeclass = []
    for tc in sorted({u["time_class"] for u in with_clock if u.get("time_class")}):
        items = [u for u in with_clock if u["time_class"] == tc]
        spent_by_timeclass.append({
            "time_class": tc, "moves": len(items),
            "avg_spent": round(mean([u["f"]["spent"] for u in items]), 2),
            "accuracy": round(mean([u["acc"] for u in items]), 2),
            "avg_clock_frac": round(mean([u["f"]["clock_frac"] for u in items if u["f"].get("clock_frac") is not None]) or 0, 3),
        })
    tp = quality["time_pressure"]
    return {
        "available": True, "clock_moves": len(with_clock),
        "think": {
            "avg_spent": round(mean(spent_all), 2), "median_spent": round(median(spent_all), 2),
            "avg_on_good_moves": round(mean(best_spent), 2) if best_spent else None,
            "avg_on_errors": round(mean(err_spent), 2) if err_spent else None,
            "p25_spent": round(percentile(spent_all, 0.25), 2), "p75_spent": round(percentile(spent_all, 0.75), 2),
        },
        "by_phase": by_phase,
        "by_time_spent": quality["by_time_spent"],
        "by_clock": quality["by_clock"],
        "by_time_class": spent_by_timeclass,
        "time_pressure": tp,
        "instant": _group_stats(instant), "fast": _group_stats(fast), "slow": _group_stats(slow),
        "instant_share": round(100.0 * len(instant) / len(with_clock), 1),
        "fast_share": round(100.0 * len(fast) / len(with_clock), 1),
        "timeout": {
            "losses_on_time": len(clock_losses), "wins_on_time": len(clock_wins),
            "loss_share": round(100.0 * len(clock_losses) / max(1, total_losses), 1),
            "per_100_games": round(100.0 * len(clock_losses) / max(1, len(rows)), 1),
            "wins_on_time_share": round(100.0 * len(clock_wins) / max(1, total_wins), 1),
            "examples": [{"game_id": r["id"], "url": r["url"], "opp_username": r["opp_username"], "time_class": r["time_class"], "date": r["date"], "opening_family": r["opening_family"]} for r in clock_losses[:5]],
        },
        "pace": {
            "avg_game_minutes": round(mean(mpm), 1) if mpm else None,
            "flag_risk_games": len(flag_games),
            "flag_risk_share": round(100.0 * len(flag_games) / max(1, len(an)), 1),
            "avg_min_clock_frac": round(mean([r["min_clock_frac"] for r in flag_games]), 3) if flag_games else None,
        },
        "avg_clock_frac": round(mean([u["f"]["clock_frac"] for u in with_clock if u["f"].get("clock_frac") is not None]) or 0, 3),
    }


# ----------------------------------------------------------------------------
# Psychology
# ----------------------------------------------------------------------------
def _aggregate_psychology(rows: list[dict], ups: list[dict], time_agg: dict) -> dict:
    an = [r for r in rows if r.get("analyzed")]
    # --- Tilt / momentum -----------------------------------------------------
    def _slice_stats(sub: list[dict]) -> dict:
        if not sub:
            return {"games": 0, "score_pct": None, "accuracy": None, "w_err": None}
        return {
            "games": len(sub),
            "score_pct": round(100.0 * mean([_score_result(r["user_result"]) for r in sub]), 1),
            "accuracy": round(mean([r["accuracy_user"] for r in sub if r.get("accuracy_user") is not None]), 2) if any(r.get("accuracy_user") is not None for r in sub) else None,
            "w_err": round(mean([r["w_err_user"] for r in sub if r.get("w_err_user") is not None]), 2) if any(r.get("w_err_user") is not None for r in sub) else None,
        }
    after = {"win": [], "loss": [], "draw": []}
    for i in range(1, len(an)):
        prev = an[i - 1]["user_result"]
        if prev in after:
            after[prev].append(an[i])
    tilt = {
        "after_win": _slice_stats(after["win"]), "after_loss": _slice_stats(after["loss"]),
        "after_draw": _slice_stats(after["draw"]), "baseline": _slice_stats(an),
    }
    if tilt["after_loss"]["accuracy"] is not None and tilt["after_win"]["accuracy"] is not None:
        tilt["accuracy_gap_loss_minus_win"] = round(tilt["after_loss"]["accuracy"] - tilt["after_win"]["accuracy"], 2)
        tilt["score_gap_loss_minus_win"] = round(tilt["after_loss"]["score_pct"] - tilt["after_win"]["score_pct"], 1)
    else:
        tilt["accuracy_gap_loss_minus_win"] = None
        tilt["score_gap_loss_minus_win"] = None
    # After a sloppy game (w_err in top 25%)
    if an:
        werrs = sorted(r["w_err_user"] for r in an if r.get("w_err_user") is not None)
        thr = percentile(werrs, 0.75) if werrs else None
        sloppy_next = []
        for i in range(len(an) - 1):
            if thr is not None and (an[i].get("w_err_user") or 0) >= thr:
                sloppy_next.append(an[i + 1])
        tilt["after_sloppy_game"] = _slice_stats(sloppy_next)
    else:
        tilt["after_sloppy_game"] = _slice_stats([])

    # --- Streaks -------------------------------------------------------------
    max_w = max_l = cur_len = 0
    cur_type = None
    w_streak = l_streak = 0
    for r in rows:
        res = r["user_result"]
        if cur_type == res:
            cur_len += 1
        else:
            cur_type, cur_len = res, 1
        if res == "win":
            w_streak += 1
            l_streak = 0
            max_w = max(max_w, w_streak)
        elif res == "loss":
            l_streak += 1
            w_streak = 0
            max_l = max(max_l, l_streak)
        else:
            w_streak = l_streak = 0
    streaks = {
        "max_win_streak": max_w, "max_loss_streak": max_l,
        "current": {"type": cur_type, "length": cur_len},
    }

    # --- Sessions ------------------------------------------------------------
    sessions: list[list[dict]] = []
    cur: list[dict] = []
    for r in sorted(rows, key=lambda x: x.get("end_time") or 0):
        if not cur:
            cur = [r]
            continue
        prev_end = cur[-1].get("end_time") or 0
        gap = (r.get("start_time") or r.get("end_time") or 0) - prev_end
        if gap <= 45 * 60:
            cur.append(r)
        else:
            sessions.append(cur)
            cur = [r]
    if cur:
        sessions.append(cur)
    buckets = [("1st game", 1, 1), ("2nd game", 2, 2), ("3rd game", 3, 3), ("4th-5th", 4, 5), ("6th+", 6, 10**6)]
    by_index = []
    for name, lo, hi in buckets:
        sub = []
        for s in sessions:
            for idx, r in enumerate(s, start=1):
                if lo <= idx <= hi:
                    sub.append(r)
        g = _slice_stats(sub)
        g["bucket"] = name
        by_index.append(g)
    acc_first = by_index[0]["accuracy"]
    late_groups = [r for s in sessions for idx, r in enumerate(s, start=1) if idx >= 4]
    acc_late = mean([r["accuracy_user"] for r in late_groups if r.get("accuracy_user") is not None]) if late_groups else None
    sessions_agg = {
        "count": len(sessions),
        "avg_games": round(mean([len(s) for s in sessions]), 1) if sessions else None,
        "longest": max((len(s) for s in sessions), default=0),
        "by_index": by_index,
        "fatigue_delta": round(acc_late - acc_first, 2) if (acc_late is not None and acc_first is not None) else None,
    }

    # --- Time of day / weekday ----------------------------------------------
    hour_buckets = [("00-03", 0, 3), ("04-07", 4, 7), ("08-11", 8, 11), ("12-15", 12, 15), ("16-19", 16, 19), ("20-23", 20, 23)]
    by_hour = []
    for name, lo, hi in hour_buckets:
        sub = [r for r in rows if r.get("end_time") and lo <= datetime.fromtimestamp(r["end_time"], tz=timezone.utc).hour <= hi]
        g = _slice_stats(sub)
        g["bucket"] = name
        by_hour.append(g)
    by_hour_exact = []
    for h in range(24):
        sub = [r for r in rows if r.get("end_time") and datetime.fromtimestamp(r["end_time"], tz=timezone.utc).hour == h]
        if sub:
            by_hour_exact.append({"hour": h, "games": len(sub), "score_pct": round(100.0 * mean([_score_result(r["user_result"]) for r in sub]), 1),
                                  "accuracy": round(mean([r["accuracy_user"] for r in sub if r.get("accuracy_user") is not None]), 2) if any(r.get("accuracy_user") is not None for r in sub) else None})
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    by_weekday = []
    for i, dname in enumerate(days):
        sub = [r for r in rows if r.get("end_time") and datetime.fromtimestamp(r["end_time"], tz=timezone.utc).weekday() == i]
        g = _slice_stats(sub)
        g["day"] = dname
        by_weekday.append(g)

    # --- Pressure accuracy ---------------------------------------------------
    pressure = [u for u in ups if 35.0 <= u["win_before"] <= 65.0]
    pressure_stats = _group_stats(pressure)

    # --- Risk-taking ---------------------------------------------------------
    volatilities = [r.get("volatility") for r in an if r.get("volatility") is not None]
    sac_per_game = [sum(1 for u in ups if u["gid"] == r["id"] and u["sacrifice"]) for r in an]
    early_queen_games = [r for r in an if any(u["gid"] == r["id"] and u["f"].get("early_queen") for u in ups)]
    pawn_rates = [sum(1 for u in ups if u["gid"] == r["id"] and u["f"].get("is_pawn_move")) for r in an]
    risk = {
        "avg_eval_volatility": round(mean(volatilities), 2) if volatilities else None,
        "sacrifices_per_game": round(mean(sac_per_game), 2) if sac_per_game else None,
        "early_queen_game_share": round(100.0 * len(early_queen_games) / max(1, len(an)), 1),
        "pawn_moves_per_game": round(mean(pawn_rates), 1) if pawn_rates else None,
        "pressure_accuracy": pressure_stats["accuracy"], "pressure_moves": pressure_stats["moves"],
        "pressure_weighted_per_100": pressure_stats["weighted_per_100"],
    }

    return {
        "tilt": tilt, "streaks": streaks, "sessions": sessions_agg,
        "by_hour": by_hour, "by_hour_exact": by_hour_exact, "by_weekday": by_weekday,
        "risk": risk,
    }


# ----------------------------------------------------------------------------
# Features (positional / activity averages over user moves)
# ----------------------------------------------------------------------------
def _aggregate_features(ups: list[dict]) -> dict:
    if not ups:
        return {}
    mid = [u for u in ups if u["phase"] != "endgame"]
    base = mid if mid else ups

    def avg(key, items=None, default=0.0):
        items = base if items is None else items
        vals = [u["f"].get(key) for u in items if u["f"].get(key) is not None]
        return round(mean(vals), 2) if vals else default
    late = [u for u in ups if u["move_num"] >= 10]
    castled_share = (sum(1 for u in late if u["f"].get("castled")) / len(late)) if late else 0.0
    return {
        "avg_mobility": avg("mobility"), "avg_opp_mobility": avg("opp_mobility"),
        "avg_mobility_diff": round(avg("mobility") - avg("opp_mobility"), 2),
        "avg_center": avg("center"), "avg_opp_center": avg("opp_center"),
        "avg_space": avg("space"),
        "avg_doubled": avg("doubled"), "avg_isolated": avg("isolated"), "avg_passed": avg("passed"),
        "avg_islands": avg("islands"), "avg_connected": avg("connected"),
        "avg_center_pawns": avg("center_pawns"), "avg_advanced_pawns": avg("advanced_pawns"),
        "avg_king_shield": avg("king_shield"), "avg_king_open_near": avg("king_open_near"),
        "avg_king_zone_attacks": avg("king_zone_attacks"),
        "avg_loose": avg("loose_count"), "avg_loose_undefended": avg("loose_undefended"),
        "avg_loose_value": avg("loose_value"),
        "avg_opp_loose": avg("opp_loose_count"),
        "avg_bishop_pair_share": round(100.0 * sum(1 for u in base if u["f"].get("bishop_pair")) / len(base), 1),
        "avg_rooks_open": avg("rooks_open"), "avg_outposts": avg("outposts"),
        "avg_developed_minors": avg("developed_minors"),
        "castled_share_late": round(100.0 * castled_share, 1),
        "avg_queens": avg("queens"),
        "move_rates": {
            "check": round(100.0 * sum(1 for u in ups if u["f"].get("is_check")) / len(ups), 2),
            "capture": round(100.0 * sum(1 for u in ups if u["f"].get("is_capture")) / len(ups), 2),
            "pawn": round(100.0 * sum(1 for u in ups if u["f"].get("is_pawn_move")) / len(ups), 2),
            "queen": round(100.0 * sum(1 for u in ups if u["f"].get("is_queen_move")) / len(ups), 2),
            "minor": round(100.0 * sum(1 for u in ups if u["f"].get("is_minor_move")) / len(ups), 2),
            "rook": round(100.0 * sum(1 for u in ups if u["f"].get("is_rook_move")) / len(ups), 2),
            "king": round(100.0 * sum(1 for u in ups if u["f"].get("is_king_move")) / len(ups), 2),
            "castle": round(100.0 * sum(1 for u in ups if u["f"].get("is_castle")) / len(ups), 2),
            "sacrifice": round(100.0 * sum(1 for u in ups if u["f"].get("sacrifice")) / len(ups), 2),
            "tactical_motif": round(100.0 * sum(1 for u in ups if u["f"].get("tactical_motif")) / len(ups), 2),
            "promotion": round(100.0 * sum(1 for u in ups if u["f"].get("is_promo")) / len(ups), 2),
        },
    }


def _structure_index(feat: dict) -> float:
    if not feat:
        return 50.0
    val = (
        58.0
        - feat.get("avg_doubled", 0) * 7.0
        - feat.get("avg_isolated", 0) * 5.0
        + feat.get("avg_passed", 0) * 7.0
        + feat.get("avg_connected", 0) * 1.2
        + feat.get("avg_center_pawns", 0) * 3.5
        + (feat.get("avg_space", 0) - 14.0) * 0.6
    )
    return round(clamp(val, 0.0, 100.0), 1)


# ----------------------------------------------------------------------------
# Results & ratings
# ----------------------------------------------------------------------------
def _aggregate_results(selected_games: list[dict], rows: list[dict]) -> dict:
    games = sorted(selected_games, key=lambda g: g.get("end_time") or 0)
    by_id = {r["id"]: r for r in rows if r.get("analyzed")}

    def _res(g: dict) -> str:
        return g.get("user_result") or "loss"

    def _acc_of(g: dict):
        r = by_id.get(g["id"])
        return r.get("accuracy_user") if r else None

    def _agg(glist: list[dict]) -> dict:
        n = len(glist)
        if not n:
            return {"games": 0, "wins": 0, "draws": 0, "losses": 0, "score_pct": None, "accuracy": None}
        w = sum(1 for g in glist if _res(g) == "win")
        d = sum(1 for g in glist if _res(g) == "draw")
        l = n - w - d
        accs = [_acc_of(g) for g in glist if _acc_of(g) is not None]
        acc = sum(accs) / len(accs) if accs else None
        return {
            "games": n, "wins": w, "draws": d, "losses": l,
            "score_pct": round(100.0 * (w + 0.5 * d) / n, 1),
            "accuracy": round(acc, 2) if acc is not None else None,
        }

    def _rating_stats(glist: list[dict]) -> dict:
        ratings = [(g["end_time"], g["user_rating"]) for g in glist if g.get("user_rating")]
        if not ratings:
            return {"start": None, "end": None, "peak": None, "low": None, "change": None}
        ratings.sort()
        start, end = ratings[0][1], ratings[-1][1]
        vals = [v for _, v in ratings]
        return {"start": start, "end": end, "peak": max(vals), "low": min(vals), "change": end - start}

    def _perf(glist: list[dict]) -> dict:
        n = len(glist)
        if not n:
            return {"expected_score_pct": None, "actual_score_pct": None, "luck_delta": None, "performance_rating": None, "avg_opp_rating": None}
        opp = [g["opp_rating"] for g in glist if g.get("opp_rating")]
        mine = [g["user_rating"] for g in glist if g.get("user_rating")]
        expected = []
        for g in glist:
            if g.get("user_rating") and g.get("opp_rating"):
                expected.append(_elo_expected(g["user_rating"] - g["opp_rating"]))
        actual = sum(_score_result(_res(g)) for g in glist) / n
        avg_opp = mean(opp)
        return {
            "expected_score_pct": round(100.0 * mean(expected), 1) if expected else None,
            "actual_score_pct": round(100.0 * actual, 1),
            "luck_delta": round(100.0 * (actual - mean(expected)), 1) if expected else None,
            "performance_rating": _perf_rating(avg_opp, 100.0 * actual),
            "avg_opp_rating": round(avg_opp, 1) if avg_opp is not None else None,
            "avg_user_rating": round(mean(mine), 1) if mine else None,
        }

    by_time_class = {}
    for tc in sorted({g.get("time_class") or "unknown" for g in games}):
        sub = [g for g in games if (g.get("time_class") or "unknown") == tc]
        d = _agg(sub)
        d.update(_rating_stats(sub))
        d.update(_perf(sub))
        by_time_class[tc] = d
    primary = max(by_time_class.items(), key=lambda kv: kv[1]["games"])[0] if by_time_class else None

    by_color = {}
    for col in ("white", "black"):
        sub = [g for g in games if g.get("user_color") == col]
        d = _agg(sub)
        d.update(_rating_stats(sub))
        by_color[col] = d

    # Rating difference buckets (user rating - opponent rating)
    diff_buckets = [("Much lower rated (< -150)", -10**9, -150), ("Lower rated (-150 to -50)", -150, -50),
                    ("Similar (±50)", -50, 50), ("Higher rated (50 to 150)", 50, 150), ("Much higher rated (> 150)", 150, 10**9)]
    by_rating_diff = []
    for name, lo, hi in diff_buckets:
        sub = [g for g in games if g.get("user_rating") and g.get("opp_rating") and lo <= (g["user_rating"] - g["opp_rating"]) < hi]
        d = _agg(sub)
        exp = [ _elo_expected(g["user_rating"] - g["opp_rating"]) for g in sub]
        d["bucket"] = name
        d["expected_score_pct"] = round(100.0 * mean(exp), 1) if exp else None
        d["rating_span"] = [lo if lo > -10**8 else None, hi if hi < 10**8 else None]
        by_rating_diff.append(d)

    upsets = []
    bad_losses = []
    for g in games:
        if g.get("user_rating") and g.get("opp_rating"):
            diff = g["opp_rating"] - g["user_rating"]  # positive = opponent higher rated
            if _res(g) == "win" and diff >= 100:
                upsets.append({"game_id": g["id"], "url": g.get("url"), "opp_username": g.get("opp_username"), "opp_rating": g.get("opp_rating"),
                               "user_rating": g.get("user_rating"), "time_class": g.get("time_class"), "date": g.get("date"),
                               "opening_family": g.get("opening_family"), "accuracy": _acc_of(g)})
            if _res(g) == "loss" and diff <= -100:
                bad_losses.append({"game_id": g["id"], "url": g.get("url"), "opp_username": g.get("opp_username"), "opp_rating": g.get("opp_rating"),
                                   "user_rating": g.get("user_rating"), "time_class": g.get("time_class"), "date": g.get("date"),
                                   "opening_family": g.get("opening_family"), "accuracy": _acc_of(g)})
    upsets.sort(key=lambda x: -(x["opp_rating"] - x["user_rating"]))
    bad_losses.sort(key=lambda x: (x["opp_rating"] - x["user_rating"]))

    # Termination reason breakdowns
    won_by = Counter(g.get("termination_reason") or "other" for g in games if _res(g) == "win")
    lost_by = Counter(g.get("termination_reason") or "other" for g in games if _res(g) == "loss")
    drawn_by = Counter(g.get("termination_reason") or "other" for g in games if _res(g) == "draw")

    # Rating series per class and overall
    rating_series_by_class: dict[str, list] = {}
    for tc in by_time_class:
        series = []
        for g in games:
            if (g.get("time_class") or "unknown") != tc or not g.get("user_rating"):
                continue
            r = by_id.get(g["id"])
            series.append({
                "end_time": g["end_time"], "date": g.get("date"), "rating": g["user_rating"],
                "opp_rating": g.get("opp_rating"), "result": _res(g), "game_id": g["id"],
                "accuracy": _acc_of(g), "opening_family": g.get("opening_family"),
                "time_class": tc,
            })
        rating_series_by_class[tc] = series

    return {
        "overall": {"summary": _agg(games), "ratings": _rating_stats(games), "performance": _perf(games)},
        "by_time_class": by_time_class, "primary_time_class": primary,
        "by_color": by_color, "by_rating_diff": by_rating_diff,
        "upsets": upsets[:8], "bad_losses": bad_losses[:8],
        "terminations": {"won_by": dict(won_by), "lost_by": dict(lost_by), "drawn_by": dict(drawn_by)},
        "rating_series_by_class": rating_series_by_class,
    }


# ----------------------------------------------------------------------------
# Trends
# ----------------------------------------------------------------------------
def _aggregate_trends(rows: list[dict], openings: dict) -> dict:
    an = [r for r in rows if r.get("analyzed")]
    series = []
    for i, r in enumerate(an):
        series.append({
            "index": len(series) + 1, "game_id": r["id"], "date": r["date"], "end_time": r["end_time"],
            "accuracy": r["accuracy_user"], "accuracy_opp": r["accuracy_opp"],
            "w_err": r["w_err_user"], "blunder_per_100": round(100.0 * (r["labels_user"].get("blunder", 0)) / max(1, r["user_moves"]), 2),
            "rating": r["user_rating"], "user_result": r["user_result"], "time_class": r["time_class"],
            "opening_family": r["opening_family"], "opp_username": r["opp_username"], "opp_rating": r["opp_rating"],
        })
    # Rolling 10-game averages
    win = 10
    for i, s in enumerate(series):
        lo = max(0, i - win + 1)
        chunk = series[lo:i + 1]
        accs = [c["accuracy"] for c in chunk if c["accuracy"] is not None]
        s["rolling_accuracy"] = round(mean(accs), 2) if accs else None
        s["rolling_w_err"] = round(mean([c["w_err"] for c in chunk if c["w_err"] is not None]), 2) if chunk else None
    # Monthly aggregates (from all rows, not only analyzed)
    months: dict[str, dict] = {}
    for r in rows:
        if not r.get("end_time"):
            continue
        mkey = datetime.fromtimestamp(r["end_time"], tz=timezone.utc).strftime("%Y-%m")
        d = months.setdefault(mkey, {"month": mkey, "games": 0, "wins": 0, "draws": 0, "losses": 0, "score": 0.0, "acc": [], "werr": [], "blunder_moves": 0, "user_moves": 0})
        d["games"] += 1
        res = r["user_result"]
        d["wins" if res == "win" else "draws" if res == "draw" else "losses"] += 1
        d["score"] += _score_result(res)
        if r.get("analyzed"):
            if r.get("accuracy_user") is not None:
                d["acc"].append(r["accuracy_user"])
            if r.get("w_err_user") is not None:
                d["werr"].append(r["w_err_user"])
            d["blunder_moves"] += (r["labels_user"].get("blunder", 0))
            d["user_moves"] += r.get("user_moves") or 0
    monthly = []
    for mkey in sorted(months):
        d = months[mkey]
        monthly.append({
            "month": mkey, "games": d["games"], "wins": d["wins"], "draws": d["draws"], "losses": d["losses"],
            "score_pct": round(100.0 * d["score"] / d["games"], 1),
            "accuracy": round(mean(d["acc"]), 2) if d["acc"] else None,
            "w_err": round(mean(d["werr"]), 2) if d["werr"] else None,
            "blunder_per_100": round(100.0 * d["blunder_moves"] / max(1, d["user_moves"]), 2),
        })
    # Daily activity
    days: dict[str, dict] = {}
    for r in rows:
        if not r.get("end_time"):
            continue
        dkey = datetime.fromtimestamp(r["end_time"], tz=timezone.utc).strftime("%Y-%m-%d")
        d = days.setdefault(dkey, {"date": dkey, "games": 0, "score": 0.0, "acc": []})
        d["games"] += 1
        d["score"] += _score_result(r["user_result"])
        if r.get("analyzed") and r.get("accuracy_user") is not None:
            d["acc"].append(r["accuracy_user"])
    activity = [{"date": k, "games": v["games"], "score_pct": round(100.0 * v["score"] / v["games"], 1),
                 "accuracy": round(mean(v["acc"]), 2) if v["acc"] else None} for k, v in sorted(days.items())]
    return {
        "game_series": series, "monthly": monthly, "activity_by_day": activity,
        "opening_accuracy_by_move": openings.get("accuracy_by_move", []),
    }


# ----------------------------------------------------------------------------
# Context assembly
# ----------------------------------------------------------------------------
def _aggregate_all(selected_games: list[dict], analyses: dict[str, dict]) -> dict:
    rows = _build_rows(selected_games, analyses)
    ups = _build_ups(rows, analyses)
    quality = _aggregate_quality(ups, rows, analyses)
    tactics = _aggregate_tactics(ups, rows, analyses, quality)
    openings = _aggregate_openings(ups, rows)
    endgames = _aggregate_endgames(ups, rows)
    conversion = _aggregate_conversion(rows)
    time_agg = _aggregate_time(ups, rows, quality)
    psych = _aggregate_psychology(rows, ups, time_agg)
    feats = _aggregate_features(ups)
    results = _aggregate_results(selected_games, rows)
    trends = _aggregate_trends(rows, openings)
    return {
        "rows": rows, "ups": ups, "quality": quality, "tactics": tactics, "openings": openings,
        "endgames": endgames, "conversion": conversion, "time": time_agg, "psych": psych,
        "features": feats, "structure_index": _structure_index(feats), "results": results, "trends": trends,
    }


def _meta_block(username: str, idx: dict, flt: dict, selected: list[dict], analyses: dict[str, dict], ctx: dict) -> dict:
    analyzed = [r for r in ctx["rows"] if r.get("analyzed")]
    cov = fetch.archive_coverage(idx)
    presets = sorted({analyses[r["id"]].get("preset") for r in analyzed if analyses.get(r["id"], {}).get("preset")})
    base_depths = sorted({analyses[r["id"]].get("base_depth") for r in analyzed if analyses.get(r["id"], {}).get("base_depth")})
    crit_depths = sorted({analyses[r["id"]].get("critical_depth") for r in analyzed if analyses.get(r["id"], {}).get("critical_depth")})
    engine = next((analyses[r["id"]].get("engine") for r in analyzed if analyses.get(r["id"], {}).get("engine")), "Stockfish")
    dates = [g.get("end_time") for g in selected if g.get("end_time")]
    deep_positions = sum(analyses[r["id"]]["summary"].get("deep_positions") or 0 for r in analyzed)
    total_positions = sum(analyses[r["id"]]["summary"].get("total_positions") or 0 for r in analyzed)
    return {
        "username": username, "generated_at": int(time.time()), "version": config.VERSION,
        "filters": flt, "filter_label": filters.filter_label(flt),
        "games_selected": len(selected), "games_total_history": len(idx.get("games", [])),
        "history_complete": not bool(cov.get("partial")),
        "cached_months": cov.get("cached_months"), "archives_total": cov.get("archives"),
        "games_analyzed": len(analyzed),
        "analysis_coverage": round(len(analyzed) / max(1, len(selected)), 3),
        "user_moves_analyzed": ctx["quality"]["moves"],
        "opp_moves_analyzed": ctx["quality"]["opp_moves"],
        "date_from": iso_date(min(dates)) if dates else None, "date_to": iso_date(max(dates)) if dates else None,
        "presets": presets, "base_depths": base_depths, "critical_depths": crit_depths,
        "engine": engine or "Stockfish",
        "deep_positions": deep_positions, "total_positions": total_positions,
        "data_sources": ["Chess.com public API (games, profile, stats)", "Stockfish two-pass local engine analysis", "python-chess board feature extraction"],
        "chesscom_stats": idx.get("stats") or {},
        "history_meta": idx.get("meta") or {},
    }


def _comparison(username: str, idx: dict, analyses: dict, flt: dict, current_core: dict) -> dict | None:
    """Compare the selected window with the previous window of equal length."""
    since, until = flt.get("since"), flt.get("until")
    all_games = idx.get("games", [])
    if not all_games:
        return None
    all_times = [g.get("end_time") or 0 for g in all_games]
    data_min, data_max = min(all_times), max(all_times)
    if since is None and until is None:
        return None
    if since is None:
        since = max(data_min, until - 365 * 86400)
    if until is None:
        until = data_max
    duration = max(86400, until - since + 1)
    p_since, p_until = since - duration, since - 1
    pflt = dict(flt)
    pflt["since"], pflt["until"] = p_since, p_until
    prev_selected = filters.filter_games(all_games, pflt)
    if not prev_selected:
        return None
    prev_core = _aggregate_all(prev_selected, analyses)

    def _summary(core: dict, selected_count: int) -> dict:
        q = core["quality"]
        res = core["results"]["overall"]["summary"]
        return {
            "games": selected_count,
            "accuracy": q["accuracy"], "score_pct": res["score_pct"],
            "weighted_per_100": q["rates"]["weighted"], "blunder_per_100": q["rates"]["blunder"],
            "conversion_rate": core["conversion"]["conversion_rate"],
        }
    cur = _summary(current_core, len(filters.filter_games(all_games, flt)))
    prev = _summary(prev_core, len(prev_selected))
    deltas = {}
    for k in ("accuracy", "score_pct", "weighted_per_100", "blunder_per_100"):
        if cur.get(k) is not None and prev.get(k) is not None:
            deltas[k] = round(cur[k] - prev[k], 2)
        else:
            deltas[k] = None
    if cur.get("conversion_rate") is not None and prev.get("conversion_rate") is not None:
        deltas["conversion_rate"] = round((cur["conversion_rate"] - prev["conversion_rate"]) * 100, 1)
    else:
        deltas["conversion_rate"] = None
    return {
        "previous_period": {"from": iso_date(p_since), "to": iso_date(p_until), **prev},
        "current_period": {"from": iso_date(since), "to": iso_date(until), **cur},
        "deltas": deltas,
    }


def build_profile(
    username: str, idx: dict, flt: dict, *,
    analyses: dict[str, dict] | None = None, include_comparison: bool = True,
) -> dict:
    from . import skills as skills_mod

    if analyses is None:
        analyses = load_all_analyses(username)
    selected = filters.filter_games(idx.get("games", []), flt)
    core = _aggregate_all(selected, analyses)
    meta = _meta_block(username, idx, flt, selected, analyses, core)

    # Skills, archetype, overview narrative, training plan (in skills.py)
    skill_out = skills_mod.build_skill_model(username, core, meta)
    profile = {
        "meta": meta,
        "overview": skill_out["overview"],
        "skills": skill_out["skills"],
        "radar": skill_out["radar"],
        "playstyle": skill_out["playstyle"],
        "quality": core["quality"],
        "tactics": core["tactics"],
        "openings": core["openings"],
        "endgames": core["endgames"],
        "conversion": core["conversion"],
        "time": core["time"],
        "psychology": core["psych"],
        "features": core["features"],
        "results": core["results"],
        "trends": core["trends"],
        "training_plan": skill_out["training_plan"],
    }
    if include_comparison:
        profile["comparison"] = _comparison(username, idx, analyses, flt, core)
    else:
        profile["comparison"] = None
    return profile


def build_game_rows(selected_games: list[dict], analyses: dict[str, dict]) -> list[dict]:
    """Public helper for game-list endpoints: rich per-game rows without full aggregation."""
    return _build_rows(selected_games, analyses)


def compute_profile(
    username: str, *, since=None, until=None, time_classes=None, color=None,
    rated_only: bool = False, include_comparison: bool = True,
) -> dict:
    idx = fetch.load_index(username)
    if not idx:
        raise FileNotFoundError(f"No locally cached games for '{username}'. Fetch first.")
    flt = filters.normalize_filters(since=since, until=until, time_classes=time_classes, color=color, rated_only=rated_only)
    return build_profile(username, idx, flt, include_comparison=include_comparison)
