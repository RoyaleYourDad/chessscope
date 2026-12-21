"""Evaluation math, move classification, accuracy and label bookkeeping.

Conventions
-----------
* Position evals (`cp`, `mate`) are always from White's point of view.
  - `cp` is centipawns, clamped to +/-12000 for display/stat purposes.
  - `mate` is None, or a signed mate distance: >0 White delivers mate in N,
    <0 Black delivers mate in N. A checkmate that is already on the board is
    encoded as cp=+/-12000 with mate=0 (mated side to move loses).
* Move evaluations (`win_before`, `win_after`, `cp_loss`, `delta_win`) are from
  the mover's point of view.
"""
from __future__ import annotations

import math
from typing import Any

CP_CAP = 10000
MATE_CP = 12000
ACC_A = 103.1668
ACC_B = 0.04354
ACC_C = 3.1669

SEVERITY_ORDER = ["best", "excellent", "good", "inaccuracy", "mistake", "blunder"]
LABEL_ORDER = ["brilliant", "great", "best", "excellent", "good", "inaccuracy", "mistake", "miss", "blunder"]
LABEL_NAMES = {
    "brilliant": "Brilliant", "great": "Great", "best": "Best", "excellent": "Excellent",
    "good": "Good", "inaccuracy": "Inaccuracy", "mistake": "Mistake", "miss": "Miss",
    "blunder": "Blunder", "forced": "Forced",
}
# Win% drop thresholds (mover perspective).
TH_BLUNDER = 20.0
TH_MISTAKE = 12.0
TH_INACCURACY = 6.0
TH_GOOD = 3.0
TH_EXCELLENT = 0.8


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def winprob_white(pos: dict) -> float:
    """Win probability for White (0..100) from a position evaluation dict."""
    mate = pos.get("mate")
    if mate is not None:
        # Already-mated boards use mate == 0 with the sign carried by cp.
        if mate == 0:
            return 100.0 if pos.get("cp", 0) > 0 else 0.0
        return 100.0 if mate > 0 else 0.0
    cp = clamp(float(pos.get("cp") or 0), -CP_CAP, CP_CAP)
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(-0.00368208 * cp)) - 1.0)


def winprob_from_cp(cp: float) -> float:
    cp = clamp(cp, -CP_CAP, CP_CAP)
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(-0.00368208 * cp)) - 1.0)


def winprob_mover(pos: dict, mover_color: str) -> float:
    wp = winprob_white(pos)
    return wp if mover_color == "white" else 100.0 - wp


def effective_cp_mover(pos: dict, mover_color: str) -> float:
    """Mover-POV effective centipawns (mate-aware, bounded)."""
    cp = float(pos.get("cp") or 0)
    if mover_color == "black":
        cp = -cp
    return clamp(cp, -MATE_CP, MATE_CP)


def mate_mover(pos: dict, mover_color: str) -> int | None:
    """Signed mate distance from mover POV (positive = mover delivers mate)."""
    m = pos.get("mate")
    if m is None:
        return None
    if m == 0:
        return 0 if (pos.get("cp", 0) > 0) == (mover_color == "white") else -0
    return m if mover_color == "white" else -m


def format_eval(cp: int | None, mate: int | None) -> str:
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
        if m == 0:
            m = 0
    return format_eval(cp, m)


def other_color(color: str) -> str:
    return "black" if color == "white" else "white"


def accuracy_from_drop(drop: float) -> float:
    """Lichess-style move accuracy (0..100) from win-percentage drop."""
    drop = max(0.0, drop)
    return clamp(ACC_A * math.exp(-ACC_B * drop) - ACC_C, 0.0, 100.0)


def move_eval(pos_before: dict, pos_after: dict, mover_color: str, played_uci: str) -> dict:
    """Compute all evaluation-derived numbers for one played move."""
    wb = winprob_mover(pos_before, mover_color)
    wa = winprob_mover(pos_after, mover_color)
    drop = max(0.0, wb - wa)
    cp_b = effective_cp_mover(pos_before, mover_color)
    cp_a = effective_cp_mover(pos_after, mover_color)
    cp_loss = max(0.0, cp_b - cp_a)
    best_line = pos_before["lines"][0] if pos_before.get("lines") else None
    best_uci = best_line["move"] if best_line else None
    mb = mate_mover(pos_before, mover_color)
    ma = mate_mover(pos_after, mover_color)
    n_legal = pos_before.get("n_legal")
    only_move = (n_legal == 1) or (played_uci == best_uci and pos_before.get("second_gap_cp") is None and n_legal == 1)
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


def classify(ev: dict, pos_before: dict, *, sacrifice: bool = False) -> dict:
    """Classify a move: severity (quality), display label and special flags."""
    played_is_best = ev["played_is_best"]
    drop = ev["delta_win"]
    best_line = pos_before["lines"][0] if pos_before.get("lines") else None
    second_gap = pos_before.get("second_gap_cp")  # cp gap between 1st and 2nd line, mover POV
    n_legal = pos_before.get("n_legal") or 0
    only_move = n_legal == 1

    if played_is_best:
        severity = "best"
    elif drop >= TH_BLUNDER:
        severity = "blunder"
    elif drop >= TH_MISTAKE:
        severity = "mistake"
    elif drop >= TH_INACCURACY:
        severity = "inaccuracy"
    elif drop >= TH_GOOD:
        severity = "good"
    elif drop >= TH_EXCELLENT:
        severity = "excellent"
    else:
        severity = "excellent"

    # --- Missed forced mate / missed clear win ------------------------------
    mb, ma = ev["mate_before"], ev["mate_after"]
    missed_mate = bool(
        not played_is_best and mb is not None and mb > 0 and mb <= 8
        and (ma is None or ma <= 0)
        and drop >= 3.0
    )
    wb, wa = ev["win_before"], ev["win_after"]
    missed_win = bool(
        not missed_mate and not played_is_best
        and wb >= 75.0 and wa < 55.0 and drop >= 12.0
    )

    # --- Brilliant: sound sacrifice that is the best move -------------------
    brilliant = bool(
        played_is_best and sacrifice and wa >= 50.0 and wb <= 96.5
        and severity == "best" and ev.get("has_pv", True)
    )
    # --- Great: unique / only-move resource in a non-trivial position ------
    great = bool(
        not brilliant and played_is_best and 10.0 <= wb <= 92.0
        and second_gap is not None and second_gap >= 150.0
    )

    if brilliant:
        label = "brilliant"
    elif great:
        label = "great"
    elif missed_mate or missed_win:
        label = "miss"
    else:
        label = severity

    return {
        "severity": severity,
        "label": label,
        "missed_mate": missed_mate,
        "missed_win": missed_win,
        "brilliant": brilliant,
        "great": great,
        "sacrifice": bool(sacrifice),
        "only_move": only_move,
    }


def label_name(label: str) -> str:
    return LABEL_NAMES.get(label, label.title())


def is_error(sev_or_label: str) -> bool:
    return sev_or_label in ("inaccuracy", "mistake", "blunder", "miss")


def error_weight(label: str) -> float:
    """Weight for error-rate metrics."""
    return {"inaccuracy": 1.0, "mistake": 2.0, "blunder": 3.5, "miss": 3.0}.get(label, 0.0)


_EST_ACC_ANCHORS = [
    (0.0, 300.0), (40.0, 400.0), (50.0, 550.0), (60.0, 750.0), (70.0, 1000.0),
    (75.0, 1250.0), (80.0, 1500.0), (83.0, 1700.0), (85.0, 1850.0), (88.0, 2050.0),
    (90.0, 2200.0), (93.0, 2450.0), (95.0, 2650.0), (97.0, 2800.0), (100.0, 3000.0),
]


def _interp_anchors(x: float, anchors: list[tuple[float, float]]) -> float:
    if x <= anchors[0][0]:
        return anchors[0][1]
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:]):
        if x <= x1:
            t = (x - x0) / (x1 - x0) if x1 > x0 else 0.0
            return y0 + t * (y1 - y0)
    return anchors[-1][1]


def estimated_rating(accuracy, acpl) -> int | None:
    """Engine estimate of playing strength (Elo-like) from move quality.

    Uses mean move accuracy (%) and average centipawn loss (ACPL) of one
    player's moves. Calculated from Stockfish analysis only, not the
    player's Chess.com rating.
    """
    parts: list[float] = []
    weights: list[float] = []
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


def summarize_plies(plies: list[dict], color: str) -> dict:
    """Aggregate accuracy / error counts for one side from analyzed plies."""
    mine = [p for p in plies if p.get("color") == color]
    n = len(mine)
    if n == 0:
        return {
            "moves": 0, "accuracy": None, "acpl": None, "labels": {},
            "errors": 0, "errors_per_100": None, "weighted_errors_per_100": None,
            "brilliant": 0, "great": 0, "blunders": 0, "mistakes": 0, "inaccuracies": 0,
            "best_rate": 0.0, "phase_accuracy": {}, "acc_std": None,
        }
    accs = [p["acc"] for p in mine if p.get("acc") is not None]
    cpls = [
        float(p["cp_loss_capped"]) if p.get("cp_loss_capped") is not None else float(p.get("cp_loss") or 0.0)
        for p in mine
    ]
    labels: dict[str, int] = {}
    for p in mine:
        labels[p["label"]] = labels.get(p["label"], 0) + 1
    phases: dict[str, list[float]] = {}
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
        "blunders": labels.get("blunder", 0),
        "mistakes": labels.get("mistake", 0) + labels.get("miss", 0),
        "inaccuracies": labels.get("inaccuracy", 0),
        "best_rate": round(100.0 * labels.get("best", 0) / n, 2),
        "phase_accuracy": {k: round(sum(v) / len(v), 2) for k, v in phases.items() if v},
    }
