"""Evaluation math, move classification, accuracy and label bookkeeping.

Chess.com-style Classification V2 (Expected Points model):
* Expected Points (EP) = winning chances from the engine eval AND the
  player's rating. 1.0 = certain win, 0.0 = certain loss, 0.5 = even.
  Lower-rated players convert advantages less reliably, so their EP curve
  is flatter (a +3 lead is not "won" at 500 Elo the way it is at 2400).
* Quality = EP lost by the move (mover POV, x100):
    Best ~0 | Excellent <2 | Good <5 | Inaccuracy <10 | Mistake <20 | Blunder >=20
* Brilliant = best/nearly-best move that is a good PIECE sacrifice,
  not already completely winning, and not bad afterwards.
* Great = a move critical to the outcome: the only good move (large EP
  gap to the second-best line) in a non-trivial position.
* Tricky = a Good/Inaccuracy move creating a sacrifice or tactical threat
  that the best move does NOT create (no retreats, no simple recaptures).
* Miss = failing to capitalize on the opponent's mistake / missing a mate.
Brilliant/Great/Tricky thresholds are more generous for lower ratings.
"""
from __future__ import annotations

import math

CP_CAP = 10000
MATE_CP = 12000
ACC_A = 103.1668
ACC_B = 0.04354
ACC_C = 3.1669
DEFAULT_RATING = 1500

SEVERITY_ORDER = ["best", "excellent", "good", "inaccuracy", "mistake", "blunder"]
LABEL_ORDER = ["brilliant", "great", "best", "excellent", "good", "tricky",
               "inaccuracy", "mistake", "miss", "blunder"]
LABEL_NAMES = {
    "brilliant": "Brilliant", "great": "Great", "best": "Best", "excellent": "Excellent",
    "good": "Good", "tricky": "Tricky", "inaccuracy": "Inaccuracy", "mistake": "Mistake",
    "miss": "Miss", "blunder": "Blunder", "forced": "Forced",
}

# Expected-points-loss cutoffs (EP points on a 0..100 scale).
TH_BEST = 0.05
TH_EXCELLENT = 2.0
TH_GOOD = 5.0
TH_INACCURACY = 10.0
TH_MISTAKE = 20.0
TH_BLUNDER = 20.0

TACTICAL_THREATS = {
    "Fork", "Pin", "Skewer", "Discovered attack", "Discovered check",
    "Double check", "Sacrifice", "Removing the defender",
    "Back-rank mate", "Smothered mate",
}
STRONG_THREATS = {
    "Fork", "Discovered check", "Double check", "Sacrifice",
    "Back-rank mate", "Smothered mate",
}


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def ep_scale(rating=None) -> float:
    """Logistic steepness: stronger players convert eval into results more reliably."""
    r = clamp(float(rating) if rating else DEFAULT_RATING, 200.0, 3000.0)
    t = clamp((r - 400.0) / 2000.0, 0.0, 1.0)
    return 0.0018 + 0.0047 * t


def ep_from_cp(cp, mate=None, rating=None) -> float:
    """Expected points for WHITE (0..1) from a White-POV eval."""
    if mate is not None:
        if mate == 0:
            return 1.0 if (cp or 0) > 0 else 0.0
        return 1.0 if mate > 0 else 0.0
    cp = clamp(float(cp or 0), -CP_CAP, CP_CAP)
    return 1.0 / (1.0 + math.exp(-ep_scale(rating) * cp))


def winprob_from_cp(cp: float, rating=None) -> float:
    if rating is None:
        cp = clamp(cp, -CP_CAP, CP_CAP)
        return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(-0.00368208 * cp)) - 1.0)
    return 100.0 * ep_from_cp(cp, None, rating)


def winprob_white(pos: dict, rating=None) -> float:
    mate = pos.get("mate")
    if mate is not None:
        if mate == 0:
            return 100.0 if pos.get("cp", 0) > 0 else 0.0
        return 100.0 if mate > 0 else 0.0
    return winprob_from_cp(float(pos.get("cp") or 0), rating)


def winprob_mover(pos: dict, mover_color: str, rating=None) -> float:
    wp = winprob_white(pos, rating)
    return wp if mover_color == "white" else 100.0 - wp


def effective_cp_mover(pos: dict, mover_color: str) -> float:
    cp = float(pos.get("cp") or 0)
    if mover_color == "black":
        cp = -cp
    return clamp(cp, -MATE_CP, MATE_CP)


def mate_mover(pos: dict, mover_color: str):
    m = pos.get("mate")
    if m is None:
        return None
    if m == 0:
        return 0 if (pos.get("cp", 0) > 0) == (mover_color == "white") else 0
    return m if mover_color == "white" else -m


def format_eval(cp, mate) -> str:
    if mate is not None:
        if mate == 0:
            return "#" if (cp or 0) > 0 else "-#"
        return f"{'#' if mate > 0 else '-#'}{abs(mate)}"
    if cp is None:
        return "?"
    v = cp / 100.0
    return f"{v:+.2f}" if abs(v) < 10 else f"{v:+.1f}"


def format_eval_mover(pos: dict, mover_color: str) -> str:
    cp = pos.get("cp")
    m = pos.get("mate")
    if mover_color == "black":
        cp = -cp if cp is not None else None
        m = -m if m is not None else None
    return format_eval(cp, m)


def other_color(color: str) -> str:
    return "black" if color == "white" else "white"


def accuracy_from_drop(drop: float) -> float:
    drop = max(0.0, drop)
    return clamp(ACC_A * math.exp(-ACC_B * drop) - ACC_C, 0.0, 100.0)


def move_eval(pos_before: dict, pos_after: dict, mover_color: str, played_uci: str, rating=None) -> dict:
    wb = winprob_mover(pos_before, mover_color, rating)
    wa = winprob_mover(pos_after, mover_color, rating)
    drop = max(0.0, wb - wa)
    cp_b = effective_cp_mover(pos_before, mover_color)
    cp_a = effective_cp_mover(pos_after, mover_color)
    cp_loss = max(0.0, cp_b - cp_a)
    best_line = pos_before["lines"][0] if pos_before.get("lines") else None
    best_uci = best_line["move"] if best_line else None
    mb = mate_mover(pos_before, mover_color)
    ma = mate_mover(pos_after, mover_color)
    n_legal = pos_before.get("n_legal")
    return {
        "win_before": round(wb, 3),
        "win_after": round(wa, 3),
        "delta_win": round(drop, 3),
        "cp_loss": round(cp_loss, 1),
        "cp_loss_capped": round(min(cp_loss, 1000.0), 1),
        "acc": round(accuracy_from_drop(drop), 2),
        "best_uci": best_uci,
        "best_san": pos_before.get("best_san"),
        "played_is_best": bool(best_uci is not None and played_uci == best_uci),
        "mate_before": mb,
        "mate_after": ma,
        "only_move": bool(n_legal == 1),
    }


def classify(ev: dict, pos_before: dict, *, sacrifice: bool = False, rating=None,
             prev_opp_error: bool = False, played_tags=None, best_tags=None,
             piece_sacrifice: bool = False, is_retreat: bool = False,
             is_recapture: bool = False) -> dict:
    """Chess.com-style classification on the Expected Points model."""
    played_tags = played_tags or []
    best_tags = best_tags or []
    played_is_best = ev["played_is_best"]
    drop = ev["delta_win"]
    wb, wa = ev["win_before"], ev["win_after"]
    n_legal = pos_before.get("n_legal") or 0
    r = float(rating) if rating else DEFAULT_RATING
    g = clamp((1800.0 - r) / 1400.0, 0.0, 1.0)  # generosity: 1 at <=400, 0 at >=1800

    if played_is_best or drop < TH_BEST:
        severity = "best"
    elif drop < TH_EXCELLENT:
        severity = "excellent"
    elif drop < TH_GOOD:
        severity = "good"
    elif drop < TH_INACCURACY:
        severity = "inaccuracy"
    elif drop < TH_MISTAKE:
        severity = "mistake"
    else:
        severity = "blunder"

    mover = "white" if pos_before.get("turn") == "w" else "black"
    lines = pos_before.get("lines") or []
    second_ep = None
    if len(lines) >= 2:
        ln = lines[1]
        e = ep_from_cp(ln.get("cp"), ln.get("mate"), r) * 100.0
        second_ep = e if mover == "white" else 100.0 - e

    mb, ma = ev["mate_before"], ev["mate_after"]
    missed_mate = bool(
        not played_is_best and mb is not None and 0 < mb <= 8
        and (ma is None or ma <= 0) and drop >= 2.0
    )
    missed_win = bool(
        not missed_mate and not played_is_best and prev_opp_error
        and wb >= 65.0 and wa < 52.0 and drop >= (10.0 - 4.0 * g)
    )

    near_best = played_is_best or drop <= (0.8 + 1.2 * g)
    brilliant = bool(
        near_best and piece_sacrifice and severity in ("best", "excellent")
        and not is_recapture
        and wa >= (50.0 - 2.0 * g) and wb <= (85.0 + 5.0 * g)
    )

    gap_thr = 12.0 - 6.0 * g
    great = bool(
        not brilliant and played_is_best and n_legal >= 2
        and second_ep is not None and (wb - second_ep) >= gap_thr
        and 8.0 <= wb <= 92.0 and not is_recapture
    )

    pt = set(played_tags) & TACTICAL_THREATS
    bt = set(best_tags) & TACTICAL_THREATS
    need = STRONG_THREATS if g < 0.35 else TACTICAL_THREATS
    tricky = bool(
        severity in ("good", "inaccuracy") and not played_is_best
        and pt and not (pt & bt) and (pt & need)
        and not is_retreat and not is_recapture
    )

    if brilliant:
        label = "brilliant"
    elif great:
        label = "great"
    elif missed_mate or missed_win:
        label = "miss"
    elif tricky:
        label = "tricky"
    else:
        label = severity

    return {
        "severity": severity,
        "label": label,
        "missed_mate": missed_mate,
        "missed_win": missed_win,
        "brilliant": brilliant,
        "great": great,
        "tricky": tricky,
        "sacrifice": bool(sacrifice),
        "only_move": n_legal == 1,
    }


def label_name(label: str) -> str:
    return LABEL_NAMES.get(label, label.title())


def is_error(sev_or_label: str) -> bool:
    return sev_or_label in ("inaccuracy", "mistake", "blunder", "miss")


def error_weight(label: str) -> float:
    return {"inaccuracy": 1.0, "mistake": 2.0, "blunder": 3.5, "miss": 3.0}.get(label, 0.0)


_EST_ACC_ANCHORS = [
    (0.0, 300.0), (40.0, 400.0), (50.0, 550.0), (60.0, 750.0), (70.0, 1000.0),
    (75.0, 1250.0), (80.0, 1500.0), (83.0, 1700.0), (85.0, 1850.0), (88.0, 2050.0),
    (90.0, 2200.0), (93.0, 2450.0), (95.0, 2650.0), (97.0, 2800.0), (100.0, 3000.0),
]


def _interp_anchors(x: float, anchors) -> float:
    if x <= anchors[0][0]:
        return anchors[0][1]
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:]):
        if x <= x1:
            t = (x - x0) / (x1 - x0) if x1 > x0 else 0.0
            return y0 + t * (y1 - y0)
    return anchors[-1][1]


def estimated_rating(accuracy, acpl):
    parts = []
    weights = []
    if accuracy is not None:
        parts.append(_interp_anchors(float(accuracy), _EST_ACC_ANCHORS))
        weights.append(0.55)
    if acpl is not None:
        acpl_est = 2700.0 - 140.0 * math.sqrt(max(0.0, float(acpl)))
        parts.append(max(400.0, min(2900.0, acpl_est)))
        weights.append(0.45)
    if not parts:
        return None
    val = sum(p * w for p, w in zip(parts, weights)) / sum(weights)
    return int(round(max(400.0, min(3000.0, val))))


def summarize_plies(plies: list, color: str) -> dict:
    mine = [p for p in plies if p.get("color") == color]
    n = len(mine)
    if n == 0:
        return {
            "moves": 0, "accuracy": None, "acpl": None, "labels": {},
            "errors": 0, "errors_per_100": None, "weighted_errors_per_100": None,
            "brilliant": 0, "great": 0, "tricky": 0, "blunders": 0, "mistakes": 0,
            "inaccuracies": 0, "best_rate": 0.0, "phase_accuracy": {}, "acc_std": None,
        }
    accs = [p["acc"] for p in mine if p.get("acc") is not None]
    cpls = [
        float(p["cp_loss_capped"]) if p.get("cp_loss_capped") is not None else float(p.get("cp_loss") or 0.0)
        for p in mine
    ]
    labels = {}
    for p in mine:
        labels[p["label"]] = labels.get(p["label"], 0) + 1
    phases = {}
    for p in mine:
        ph = p.get("phase")
        if ph:
            phases.setdefault(ph, []).append(p["acc"])
    mean_acc = sum(accs) / len(accs) if accs else None
    std = None
    if len(accs) > 1 and mean_acc is not None:
        std = math.sqrt(sum((a - mean_acc) ** 2 for a in accs) / (len(accs) - 1))
    errors = labels.get("inaccuracy", 0) + labels.get("mistake", 0) + labels.get("miss", 0) + labels.get("blunder", 0)
    weighted = sum(error_weight(p["label"]) for p in mine)
    return {
        "moves": n,
        "accuracy": round(mean_acc, 2) if mean_acc is not None else None,
        "acc_std": round(std, 2) if std is not None else None,
        "acpl": round(sum(cpls) / len(cpls), 1) if cpls else None,
        "labels": labels,
        "errors": errors,
        "errors_per_100": round(100.0 * errors / n, 2),
        "weighted_errors_per_100": round(100.0 * weighted / n, 2),
        "brilliant": labels.get("brilliant", 0),
        "great": labels.get("great", 0),
        "tricky": labels.get("tricky", 0),
        "blunders": labels.get("blunder", 0),
        "mistakes": labels.get("mistake", 0) + labels.get("miss", 0),
        "inaccuracies": labels.get("inaccuracy", 0),
        "best_rate": round(100.0 * labels.get("best", 0) / n, 2),
        "phase_accuracy": {k: round(sum(v) / len(v), 2) for k, v in phases.items() if v},
    }
