"""Skill model, archetype, narrative overview and training plan.

Turns the statistical aggregates from profile.py into 15 interpretable skills
(0-100 rubric scores with confidence), a playstyle profile, a coach-style
overview and a concrete training plan. Every score is computed transparently
from the metrics attached to the skill.
"""
from __future__ import annotations

from collections import Counter

from .profile import (
    _count_labels, _rates, _werr_counts, clamp, mean, percentile, rnd, scale, scale_down, std,
)


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
def _n(x, default: float = 0.0) -> float:
    """Coalesce None to a number for display formatting (tiny/degenerate samples)."""
    return default if x is None else x


def grade_for(score: float) -> tuple[str, str]:
    if score >= 85:
        return "S", "Elite"
    if score >= 75:
        return "A", "Excellent"
    if score >= 65:
        return "B+", "Strong"
    if score >= 55:
        return "B", "Solid"
    if score >= 45:
        return "C+", "Developing"
    if score >= 35:
        return "C", "Emerging"
    if score >= 25:
        return "D+", "Early"
    if score >= 15:
        return "D", "Beginner"
    return "E", "Foundational"


def _ex(u: dict, note: str = "") -> dict:
    return {
        "text": f"{u['move_num']}. {u['san']} vs {u['opp_username']} ({u['time_class']}, {u['opening_family']})",
        "game_id": u["gid"], "url": u["url"], "ply": u["ply"], "san": u["san"], "move_num": u["move_num"],
        "label": u["label"], "opp_username": u["opp_username"], "time_class": u["time_class"],
        "date": u["date"], "note": note,
    }


def _grp(items: list[dict]) -> dict:
    n = len(items)
    if not n:
        return {"moves": 0, "accuracy": None, "weighted_per_100": 0.0, "blunder_per_100": 0.0, "labels": {}}
    labels = _count_labels(items)
    return {
        "moves": n, "accuracy": rnd(mean([x["acc"] for x in items]), 2),
        "weighted_per_100": _rates(labels, n)["weighted"], "blunder_per_100": _rates(labels, n)["blunder"],
        "labels": labels,
    }


def _examples(ups: list[dict], pred, note_fn, *, limit: int = 3, sort_key=None) -> list[dict]:
    items = [u for u in ups if pred(u)]
    if sort_key:
        items.sort(key=sort_key)
    return [_ex(u, note_fn(u)) for u in items[:limit]]


# Static coaching content per skill.
SKILL_TEXT: dict[str, dict] = {
    "tactical_vigilance": {
        "advice": [
            "Before every move, run a fixed blunder check: opponent checks, captures and threats (especially against your queen and undefended pieces).",
            "When you see a good move, pause and look for a better one - most errors in your games come from playing the first plausible idea.",
            "Slow down in quiet, equal positions: that is where loose pieces and forks are easiest to miss.",
        ],
        "drills": [
            "Play 10 'no-blunder' games where you spend at least 5 seconds checking threats before every move.",
            "Solve 15 fork/pin/hanging-piece puzzles daily, saying the motif out loud before moving.",
            "After each game, list every move where you left a piece undefended, without engine help.",
        ],
    },
    "tactical_opportunism": {
        "advice": [
            "When your opponent errs, take 5-10 seconds to find the strongest continuation instead of rushing to punish.",
            "Scan for forcing moves first: checks, captures, threats - in that order - after every opponent mistake.",
            "If you are winning, simplify into a clearly winning endgame rather than hunting for a knockout blow.",
        ],
        "drills": [
            "Replay the missed wins listed below and find the winning move before revealing the engine line.",
            "Practice 10 'find the best punish' positions from your own games every week.",
            "Play 5 games with the rule: after every opponent move, write down their threat before choosing yours.",
        ],
    },
    "calculation": {
        "advice": [
            "Calculate candidate lines concretely (checks, captures, threats) instead of relying on how the position feels.",
            "In sharp positions, compare at least two candidate moves and look one move deeper than feels comfortable.",
            "When you have a forcing line, verify the opponent's best defence before committing.",
        ],
        "drills": [
            "Do 20 minutes of puzzle-solving where you must write the full variation before checking the solution.",
            "Take 5 of your sharpest middlegame positions and calculate two candidate moves for 5 minutes each.",
            "Play training games with a 10-minute time control to practice deeper thought per move.",
        ],
    },
    "attacking_flair": {
        "advice": [
            "When you have attacking chances, bring more pieces toward the enemy king before delivering the final blow.",
            "Open lines against a castled king with pawn breaks, then use checks and sacrifices only when the king is short of defenders.",
            "Trust your tactical eye, but verify sacrifices by calculating the opponent's forced replies.",
        ],
        "drills": [
            "Study the brilliant/great moves from your own games and identify what made them work.",
            "Solve 10 attacking puzzles with a king-safety theme (Greek gift, back-rank, double attack).",
            "Play 3 unrated attacking games with the goal of creating a sacrifice you have calculated to the end.",
        ],
    },
    "defensive_resourcefulness": {
        "advice": [
            "When behind, switch to practical defence: activate your pieces, create counter-threats and avoid passive retreating.",
            "In bad positions, trade off the opponent's most active attacker rather than grabbing marginal material.",
            "Look for perpetual check and stalemate resources - low- and mid-level games are rarely lost before you give up.",
        ],
        "drills": [
            "Review your comeback games and note the defensive resource that turned them around.",
            "Practice 10 'save the draw' puzzles from positions you would otherwise resign.",
            "Play 5 games from a deliberately worse opening setup to train resilience.",
        ],
    },
    "conversion": {
        "advice": [
            "When ahead, ask what the opponent's best counterplay is and neutralise it before improving your own position.",
            "Prefer simple, forcing conversions: win material, trade pieces and avoid unnecessary complications.",
            "Do not relax when the evaluation shows +3: keep checking threats until the opponent's position collapses.",
        ],
        "drills": [
            "Replay your blown wins below and find the move that kept the position winning.",
            "Practice 10 conversion positions (winning but not trivial) against an engine from a +3 evaluation.",
            "Play 5 games where you must win after reaching a winning position; track every conversion.",
        ],
    },
    "endgame": {
        "advice": [
            "Activate your king early in endgames - it is a fighting piece, not a spectator.",
            "Learn the core theoretical endings first: king+pawn vs king, basic rook endings (Lucena/Philidor), and bishop+knight mate.",
            "Push passed pawns with support and force trades when the resulting king and pawn ending is winning.",
        ],
        "drills": [
            "Spend 10 minutes daily on endgame theory: start with king+pawn and rook basics, then pawn races.",
            "Replay your endgame positions from the games listed and identify where the evaluation changed.",
            "Play 5 endgame-only games starting from a rook-and-pawn or king-and-pawn setup.",
        ],
    },
    "positional": {
        "advice": [
            "Develop knights toward the centre and avoid creating doubled or isolated pawns unless you gain concrete compensation.",
            "Give your pieces jobs: rooks on open files, bishops on long diagonals, knights on protected outposts.",
            "Castle early, improve your least active piece, and only then look for a tactical breakthrough.",
        ],
        "drills": [
            "After each opening, count how many pieces are still on their starting squares by move 10.",
            "Do 10 'improve the worst piece' positions: choose the piece and the route to its ideal square.",
            "Play 5 games where you castling by move 8 is a hard rule.",
        ],
    },
    "king_safety": {
        "advice": [
            "Castle within the first 8-10 moves and avoid moving the pawns in front of your king unless it is necessary.",
            "Before each move, check whether the opponent's last move threatens a fork, pin or mating idea against your king.",
            "Do not leave pieces undefended: loose pieces are the raw material of most tactical strikes.",
        ],
        "drills": [
            "Play 10 games with the rule: castle before move 8 and never move more than one pawn in front of your castled king.",
            "Before every move, check the safety of all your pieces - mark any undefended piece with a mental red flag.",
            "Review the games in your blunder gallery for king-safety and back-rank patterns.",
        ],
    },
    "opening": {
        "advice": [
            "Build a small, repeatable repertoire: one main line and one backup against each common opening you face.",
            "Follow opening principles - control the centre, develop minor pieces, castle, connect the rooks - rather than memorising moves.",
            "Review your leakiest openings below: find the first move that left the main principles and prepare a response.",
        ],
        "drills": [
            "Pick your weakest opening line from the leaks table and prepare a 4-6 move response against it.",
            "Play 5 games where you only use your chosen repertoire openings.",
            "After each game, check how many opening moves you spent on non-developing moves (early queen, repeated piece moves).",
        ],
    },
    "time_management": {
        "advice": [
            "Allocate your clock by phase: about 20% for the opening, 50% for the middlegame and keep 30% for the endgame.",
            "Avoid instant moves in critical positions; spend a few seconds on every move until move 10.",
            "When you have a winning position, slow down - most time losses happen while rushing a won game.",
        ],
        "drills": [
            "Play 5 games with a 'no moves under 2 seconds' rule for the first 10 moves.",
            "Practice 10 positions with 30 seconds on the clock to build pattern recognition under time pressure.",
            "Review your losses on time and mark the moves where you spent unnecessary time.",
        ],
    },
    "consistency": {
        "advice": [
            "Build a short pre-game routine (3 seconds of breathing, reviewing your goals) to stabilise concentration.",
            "Cut out the worst games: most rating loss comes from a few games where concentration drops, not from average play.",
            "Play fewer games per session with clear breaks instead of long marathon sessions.",
        ],
        "drills": [
            "Play at most 5 rated games per session and take a 5-minute break after every second game.",
            "After a bad game, review the first mistake before starting another game.",
            "Track your accuracy after every session and compare it with your average.",
        ],
    },
    "mental": {
        "advice": [
            "Treat a loss as data, not as a verdict: review the first real mistake, write one lesson, and move on.",
            "If a game goes wrong, remember that your opponent also makes mistakes - keep playing for the best practical chance.",
            "Start your next game after a loss with a quick blunder-check habit to avoid tilt.",
        ],
        "drills": [
            "After every loss, write down one sentence about the first turning point before you start a new game.",
            "Practice 10 positions from your lost games and find the move that kept the game alive.",
            "Play a 5-game series where you rate your concentration after each game from 1 to 5.",
        ],
    },
    "adaptability": {
        "advice": [
            "Against higher-rated opponents, play solid principled chess and avoid early complications that give away material.",
            "Against lower-rated opponents, keep the game calm and trust your tactical chances rather than forcing a win.",
            "Adjust your play to the time control and colour: prepare separate first-move plans.",
        ],
        "drills": [
            "Play 5 games against higher-rated opponents focusing on drawing/winning chances without taking big risks.",
            "Play 5 games in your weaker time control to broaden your comfort zone.",
            "Before each game, state your opponent's rating and write a one-line plan for the type of game you want.",
        ],
    },
    "endurance": {
        "advice": [
            "Keep your routine and concentration through move 30: most of your late-game mistakes come from mental fatigue.",
            "When you are ahead late in a game, simplify and focus on checkmates and pawns rather than rushing.",
            "Take breaks between sessions and avoid starting a game when you are already tired.",
        ],
        "drills": [
            "Play 5 longer games (30+ moves) and pause for 3 seconds on every move after move 30.",
            "Review your late-game errors and classify whether they were tactical or time-pressure related.",
            "Practice 10 positions from move 30+ of your own games.",
        ],
    },
}


# ----------------------------------------------------------------------------
# Skill model
# ----------------------------------------------------------------------------
def _build_skills(core: dict) -> list[dict]:
    q = core["quality"]
    t = core["tactics"]
    o = core["openings"]
    eg = core["endgames"]
    cv = core["conversion"]
    tm = core["time"]
    ps = core["psych"]
    ft = core["features"]
    ri = core["structure_index"]
    rows = core["rows"]
    ups = core["ups"]
    res = core["results"]

    n = q["moves"]
    rates = q["rates"]
    by_phase = q["by_phase"]
    by_state = q["by_state"]
    an = [r for r in rows if r.get("analyzed")]
    games_an = len(an)

    def add(sid, name, category, weight, score, conf, summary, stats, evidence, *, advice=None, drills=None):
        txt = SKILL_TEXT[sid]
        score = round(clamp(float(score), 1.0, 100.0), 1)
        g, gl = grade_for(score)
        return {
            "id": sid, "name": name, "category": category, "weight": weight,
            "score": score, "grade": g, "grade_label": gl,
            "confidence": round(clamp(conf, 0.05, 1.0), 2),
            "summary": summary, "stats": stats, "evidence": evidence,
            "advice": advice if advice is not None else txt["advice"],
            "drills": drills if drills is not None else txt["drills"],
        }

    skills: list[dict] = []

    # 1. Tactical vigilance ---------------------------------------------------
    w = rates["weighted"]
    bl = rates["blunder"]
    mk = rates["mistake"] + rates["miss"]
    inacc = rates["inaccuracy"]
    score = clamp(100.0 - 2.35 * w, 4.0, 99.0)
    conf = clamp(0.35 + 0.65 * min(1.0, n / 250.0), 0.2, 1.0)
    summary = (
        f"{bl:.1f} blunders, {mk:.1f} mistakes/misses and {inacc:.1f} inaccuracies per 100 moves "
        f"({w:.1f} weighted errors per 100; {_n(q['acpl']):.0f} centipawns lost per move). "
        + ("This is your clearest leak: games are decided by avoidable one-move errors." if score < 45 else
           "Your error rate is the foundation the other skills can build on." if score >= 65 else
           "You avoid many errors, but a few blunders per 100 moves still decide games.")
    )
    ev = _examples(
        ups, lambda u: u["label"] in ("blunder", "mistake", "miss"),
        lambda u: f"{u['san']} was {u['label']} (best {u['best_san']}, lost {u['delta_win']:.0f}% win probability)",
        limit=3, sort_key=lambda u: -u["delta_win"],
    )
    skills.append(add("tactical_vigilance", "Tactical Vigilance", "Tactics", 1.3, score, conf, summary, {
        "weighted_per_100": w, "blunder_per_100": bl, "mistake_miss_per_100": mk, "inaccuracy_per_100": inacc,
        "accuracy": q["accuracy"], "acpl": q["acpl"], "moves": n,
    }, ev))

    # 2. Tactical opportunism ------------------------------------------------
    faced = t["opp_errors_faced"]
    expl = t["opp_errors_exploited"]
    punish = (expl / faced) if faced else None
    missed = t["missed_wins_count"] + t["missed_mates_count"]
    missed_rate = 100.0 * missed / max(1, n)
    conv = cv["conversion_rate"]
    conv_c = scale((conv or 0.45) * 100.0, 25.0, 95.0) / 100.0
    freebie = scale(t["free_capture_rate"], 0.2, 3.5) / 100.0
    punish_c = punish if punish is not None else 0.5
    score = clamp(100.0 * (0.40 * punish_c + 0.25 * freebie + 0.20 * conv_c + 0.15 * max(0.0, 1.0 - missed_rate / 2.5)), 4.0, 99.0)
    if faced < 3:
        score = 50.0 + (score - 50.0) * 0.6
    conf = clamp(0.3 + 0.7 * min(1.0, (n + faced * 4) / 300.0), 0.2, 1.0)
    if faced:
        summary = (
            f"When opponents slipped, you converted {expl} of {faced} clear errors ({100 * expl / faced:.0f}%). "
            f"You found {t['free_capture_count']} winning captures of hanging/loose pieces. "
            f"You missed {t['missed_wins_count']} winning continuations and {t['missed_mates_count']} forced mates."
        )
    else:
        summary = f"No clear opponent errors were available to punish in this sample; you missed {missed} winning chances."
    ev = _examples(ups, lambda u: u["missed_win"] or u["missed_mate"] or u["label"] == "miss",
                   lambda u: f"Best was {u['best_san']} instead of {u['san']} - a winning chance slipped", limit=3, sort_key=lambda u: -u["delta_win"])
    skills.append(add("tactical_opportunism", "Tactical Opportunism", "Tactics", 1.0, score, conf, summary, {
        "opp_errors_faced": faced, "opp_errors_exploited": expl, "punish_rate": rnd(punish, 3),
        "missed_wins": t["missed_wins_count"], "missed_mates": t["missed_mates_count"], "missed_per_100": rnd(missed_rate, 2),
        "free_capture_rate": t["free_capture_rate"], "conversion_rate": conv,
    }, ev))

    # 3. Calculation & complexity --------------------------------------------
    sharp = [u for u in ups if 35.0 <= u["win_before"] <= 65.0]
    sg = _grp(sharp)
    sharp_acc = sg["accuracy"] if sg["accuracy"] is not None else q["accuracy"]
    sharp_w = sg["weighted_per_100"]
    mid = by_phase["middlegame"]
    mid_w = mid["weighted_per_100"]
    flash_rate = 100.0 * (t["brilliant_count"] + t["great_count"]) / max(1, n)
    score = clamp(
        0.35 * scale(sharp_acc, 50.0, 92.0)
        + 0.30 * clamp(100.0 - 2.3 * mid_w, 4.0, 99.0)
        + 0.20 * clamp(100.0 - 2.2 * sharp_w, 4.0, 99.0)
        + 0.15 * scale(flash_rate, 0.0, 3.0),
        4.0, 99.0)
    conf = clamp(0.3 + 0.7 * min(1.0, (n + len(sharp) * 2) / 280.0), 0.2, 1.0)
    summary = (
        f"In balanced, sharp positions you average {_n(sharp_acc):.1f}% accuracy ({sharp_w:.1f} weighted errors per 100 moves) "
        f"across {sg['moves']} moves. Your middlegame accuracy is {_n(mid['accuracy']):.1f}% "
        f"and you produced {t['brilliant_count'] + t['great_count']} brilliant/great finds."
    )
    ev = _examples(ups, lambda u: u["label"] in ("great", "brilliant"), lambda u: f"{u['san']} - {', '.join(u['tags']) or 'strong find'}", limit=3)
    skills.append(add("calculation", "Calculation & Complexity", "Calculation", 1.0, score, conf, summary, {
        "sharp_moves": sg["moves"], "sharp_accuracy": sharp_acc, "sharp_weighted_per_100": sharp_w,
        "middlegame_accuracy": mid["accuracy"], "middlegame_weighted_per_100": mid_w,
        "brilliant": t["brilliant_count"], "great": t["great_count"],
    }, ev))

    # 4. Attacking flair ------------------------------------------------------
    mr = ft.get("move_rates", {}) if ft else {}
    check_rate = mr.get("check", 0.0)
    cap_rate = mr.get("capture", 0.0)
    sac_rate = t["sacrifice_rate"]
    sound_sac = t["sound_sacrifice_rate"]
    sac_comp = scale(0.5 * sac_rate + 0.5 * sound_sac, 0.0, 2.0)
    score = clamp(
        0.22 * scale(check_rate, 2.0, 12.0)
        + 0.22 * scale(mr.get("tactical_motif", 0.0), 2.0, 14.0)
        + 0.20 * sac_comp
        + 0.18 * scale(flash_rate, 0.0, 3.0)
        + 0.18 * scale(cap_rate, 10.0, 35.0),
        4.0, 99.0)
    conf = clamp(0.35 + 0.65 * min(1.0, n / 250.0), 0.2, 1.0)
    summary = (
        f"You give check on {check_rate:.1f}% of moves, capture on {cap_rate:.1f}% and play a tactical motif "
        f"(fork, pin, sacrifice, discovered attack...) on {mr.get('tactical_motif', 0.0):.1f}% of moves. "
        f"Sacrifices: {t['sacrifices_count']} total, {t['sound_sacrifices']} sound. "
        + ("Your style is proactive and forcing." if score >= 60 else "Your play is relatively quiet; calculated aggression could add rating." if score < 45 else "You mix quiet play with tactical moments.")
    )
    ev = _examples(ups, lambda u: "Sacrifice" in u["tags"] or "Fork" in u["tags"] or "Checkmate" in u["tags"],
                   lambda u: f"{u['san']} - {', '.join(u['tags'])}", limit=3, sort_key=lambda u: -u["win_after"])
    skills.append(add("attacking_flair", "Attacking Flair", "Attack", 0.55, score, conf, summary, {
        "check_rate": check_rate, "capture_rate": cap_rate, "tactical_motif_rate": mr.get("tactical_motif", 0.0),
        "sacrifice_rate": sac_rate, "sound_sacrifice_rate": sound_sac, "brilliant_great_rate": rnd(flash_rate, 2),
    }, ev))

    # 5. Defensive resourcefulness -------------------------------------------
    bad_states = [by_state[k] for k in ("losing", "worse") if by_state[k]["moves"] > 0]
    bad_moves = sum(s["moves"] for s in bad_states)
    if bad_moves:
        acc_bad = sum(s["accuracy"] * s["moves"] for s in bad_states) / bad_moves
        w_bad = sum(s["weighted_per_100"] * s["moves"] for s in bad_states) / bad_moves
    else:
        acc_bad, w_bad = 50.0, 0.0
    rl = cv["reached_losing"]
    save_rate = cv["save_rate"]
    save_comp = scale(save_rate * 100.0, 0.0, 45.0) if (rl and save_rate is not None) else 50.0
    score = clamp(0.45 * scale(acc_bad, 40.0, 88.0) + 0.35 * save_comp + 0.20 * clamp(100.0 - 2.2 * w_bad, 4.0, 99.0), 4.0, 99.0)
    if bad_moves < 10:
        score = 50.0 + (score - 50.0) * 0.55
    conf = clamp(0.25 + 0.75 * min(1.0, (bad_moves + rl * 4) / 80.0), 0.2, 1.0)
    summary = (
        f"In worse or lost positions ({bad_moves} moves) you still play at {acc_bad:.1f}% accuracy. "
        f"You reached a losing position (<=20% win chance) in {rl} games and saved {cv['saved']} of them "
        f"({cv['comebacks']} full comebacks, {cv['draws_from_losing']} draws)."
        if rl else f"Few clearly losing positions occurred in this sample; accuracy when worse is {acc_bad:.1f}% over {bad_moves} moves."
    )
    ev = _examples(ups, lambda u: u["label"] in ("blunder", "mistake", "miss") and u["win_before"] <= 40.0,
                   lambda u: f"{u['san']} in a bad position - best was {u['best_san']}", limit=3, sort_key=lambda u: -u["delta_win"])
    skills.append(add("defensive_resourcefulness", "Defensive Resourcefulness", "Defense", 0.9, score, conf, summary, {
        "acc_when_worse": rnd(acc_bad, 2), "w_err_when_worse": rnd(w_bad, 2), "worse_moves": bad_moves,
        "reached_losing": rl, "saved": cv["saved"], "save_rate": save_rate, "comebacks": cv["comebacks"],
    }, ev))

    # 6. Conversion technique -------------------------------------------------
    rw = cv["reached_winning"]
    conv_comp = scale((conv or 0.45) * 100.0, 25.0, 95.0) if rw else 50.0
    ws = by_state["winning"]
    acc_win = ws["accuracy"] if ws["accuracy"] is not None else q["accuracy"]
    w_win = ws["weighted_per_100"] if ws["moves"] else w
    score = clamp(
        0.42 * conv_comp
        + 0.28 * scale(acc_win, 60.0, 97.0)
        + 0.18 * clamp(100.0 - 2.2 * w_win, 4.0, 99.0)
        + 0.12 * max(0.0, 100.0 - missed_rate * 30.0),
        4.0, 99.0)
    if rw < 3:
        score = 50.0 + (score - 50.0) * (0.35 + 0.65 * rw / 3.0)
    conf = clamp(0.25 + 0.75 * min(1.0, (rw * 5 + ws["moves"]) / 80.0), 0.2, 1.0)
    if rw:
        summary = (
            f"You reached a winning position (>=80% win probability) in {rw} games and won {cv['converted']} "
            f"({100 * (conv or 0):.0f}%). You let {cv['blown_wins']} slip ({cv['severe_blown_wins']} from >=90%) and missed "
            f"{t['missed_wins_count']} forced wins / {t['missed_mates_count']} mates. Accuracy while winning: {acc_win:.1f}%."
        )
    else:
        summary = "No clearly winning positions (>=80%) were reached in this sample, so conversion could not be measured reliably."
    ev = _examples(ups, lambda u: u["missed_win"] or u["missed_mate"],
                   lambda u: f"{u['san']} threw away a win - best was {u['best_san']}", limit=3, sort_key=lambda u: -u["delta_win"])
    skills.append(add("conversion", "Conversion Technique", "Conversion", 1.0, score, conf, summary, {
        "reached_winning": rw, "converted": cv["converted"], "conversion_rate": conv,
        "blown_wins": cv["blown_wins"], "severe_blown_wins": cv["severe_blown_wins"],
        "points_dropped": cv["points_dropped_from_winning"], "acc_while_winning": rnd(acc_win, 2),
        "missed_wins": t["missed_wins_count"], "missed_mates": t["missed_mates_count"],
    }, ev))

    # 7. Endgame technique ----------------------------------------------------
    ego = eg["overall"]
    eg_moves = ego["moves"]
    egs = eg["games"]["score_pct"]
    if eg_moves < 5:
        score = 50.0
        conf = 0.12
        summary = f"Only {eg_moves} endgame moves appeared in this sample - not enough to judge endgame technique yet."
    else:
        score = clamp(
            0.42 * scale(ego["accuracy"], 45.0, 92.0)
            + 0.33 * clamp(100.0 - 2.2 * ego["weighted_per_100"], 4.0, 99.0)
            + 0.25 * (scale(egs, 15.0, 85.0) if egs is not None else 50.0),
            4.0, 99.0)
        if eg_moves < 25:
            score = 50.0 + (score - 50.0) * (0.45 + 0.55 * eg_moves / 25.0)
        conf = clamp(0.2 + 0.8 * min(1.0, (eg_moves + eg["games"]["games"] * 3) / 70.0), 0.15, 1.0)
        delta_txt = ""
        if eg["accuracy_delta_vs_rest"] is not None:
            d = eg["accuracy_delta_vs_rest"]
            delta_txt = f" That is {abs(d):.1f} points {'better' if d >= 0 else 'worse'} than your non-endgame accuracy."
        summary = (
            f"You played {eg_moves} endgame moves ({ego['share']:.1f}% of your moves) at {ego['accuracy']:.1f}% accuracy "
            f"({ego['weighted_per_100']:.1f} weighted errors per 100).{delta_txt} In {eg['games']['games']} games that reached "
            f"an endgame you scored {egs:.0f}%." if egs is not None else
            f"You played {eg_moves} endgame moves at {ego['accuracy']:.1f}% accuracy."
        )
    ev = _examples(ups, lambda u: u["phase"] == "endgame" and u["label"] in ("blunder", "mistake", "miss"),
                   lambda u: f"Endgame slip: {u['san']} ({(u['f'].get('endgame_type') or 'endgame')}) - best {u['best_san']}", limit=3, sort_key=lambda u: -u["delta_win"])
    skills.append(add("endgame", "Endgame Technique", "Endgame", 0.9, score, conf, summary, {
        "endgame_moves": eg_moves, "share": ego["share"], "accuracy": ego["accuracy"],
        "weighted_per_100": ego["weighted_per_100"], "acpl": ego["acpl"], "games": eg["games"],
        "accuracy_delta_vs_rest": eg["accuracy_delta_vs_rest"], "types": eg["types"],
    }, ev))

    # 8. Positional & pawn play ----------------------------------------------
    quiet = q["quiet"]
    quiet_w = quiet["weighted_per_100"] if quiet["moves"] else w
    avg_center = ft.get("avg_center", 0.0) if ft else 0.0
    avg_space = ft.get("avg_space", 0.0) if ft else 0.0
    avg_mob = ft.get("avg_mobility", 0.0) if ft else 0.0
    score = clamp(
        0.22 * scale(avg_center, 3.2, 8.5)
        + 0.18 * scale(avg_space, 8.0, 24.0)
        + 0.20 * scale(avg_mob, 18.0, 34.0)
        + 0.20 * ri
        + 0.20 * clamp(100.0 - 2.2 * quiet_w, 4.0, 99.0),
        4.0, 99.0)
    conf = clamp(0.3 + 0.7 * min(1.0, n / 220.0), 0.2, 1.0)
    summary = (
        f"Your pawn structure index is {ri:.0f}/100 (avg doubled {ft.get('avg_doubled', 0):.2f}, isolated {ft.get('avg_isolated', 0):.2f}, "
        f"passed {ft.get('avg_passed', 0):.2f}). Average piece mobility is {avg_mob:.1f} with {avg_center:.1f} centre/expanded-centre squares controlled. "
        f"Quiet moves average {_n(quiet['accuracy']):.1f}% accuracy ({quiet_w:.1f} weighted errors per 100)." if ft else "Not enough positional features were available."
    )
    ev = _examples(ups, lambda u: u["label"] in ("blunder", "mistake", "miss") and not any("Allowed" in th or "Missed" in th for th in u["themes"]),
                   lambda u: f"Quiet slip: {u['san']} - best {u['best_san']} ({u['label']})", limit=3, sort_key=lambda u: -u["delta_win"])
    skills.append(add("positional", "Positional & Pawn Play", "Position", 0.9, score, conf, summary, {
        "structure_index": ri, "avg_center": avg_center, "avg_space": avg_space, "avg_mobility": avg_mob,
        "avg_doubled": ft.get("avg_doubled", 0.0) if ft else None, "avg_isolated": ft.get("avg_isolated", 0.0) if ft else None,
        "avg_passed": ft.get("avg_passed", 0.0) if ft else None, "quiet_accuracy": quiet["accuracy"],
        "quiet_weighted_per_100": quiet_w, "bishop_pair_share": ft.get("avg_bishop_pair_share") if ft else None,
    }, ev))

    # 9. King safety & prophylaxis -------------------------------------------
    castled = ft.get("castled_share_late", 0.0) if ft else 0.0
    hanging_rate = 100.0 * t["hanging_errors"] / max(1, n)
    br_rate = 100.0 * t["back_rank_errors"] / max(1, n)
    loose_avg = ft.get("avg_loose", 0.0) if ft else 0.0
    open_avg = ft.get("avg_king_open_near", 0.0) if ft else 0.0
    zone_avg = ft.get("avg_king_zone_attacks", 0.0) if ft else 0.0
    castled_score = scale(castled, 10.0, 85.0)
    loose_score = clamp(100.0 - loose_avg * 16.0 - hanging_rate * 11.0 - br_rate * 6.0, 4.0, 99.0)
    exposure = clamp(100.0 - zone_avg * 7.0 - open_avg * 9.0, 4.0, 99.0)
    score = clamp(0.35 * castled_score + 0.35 * loose_score + 0.30 * exposure, 4.0, 99.0)
    conf = clamp(0.3 + 0.7 * min(1.0, n / 220.0), 0.2, 1.0)
    summary = (
        f"You were castled by move 10+ in {castled:.0f}% of relevant positions. "
        f"On average {loose_avg:.2f} of your pieces were loose before your moves, and {t['hanging_errors']} errors "
        f"({hanging_rate:.1f} per 100 moves) left a piece hanging or allowed mate on the back rank. "
        f"Enemy pieces attacked your king zone {zone_avg:.1f} times per position on average."
    )
    ev = _examples(ups, lambda u: any(("hanging" in th.lower()) or ("back-rank" in th.lower()) or ("checkmate" in th.lower()) for th in u["themes"]),
                   lambda u: f"{u['san']} - {'; '.join(u['themes'])}", limit=3, sort_key=lambda u: -u["delta_win"])
    skills.append(add("king_safety", "King Safety & Prophylaxis", "Defense", 0.8, score, conf, summary, {
        "castled_share_late": castled, "avg_loose": loose_avg, "avg_loose_undefended": ft.get("avg_loose_undefended") if ft else None,
        "hanging_errors": t["hanging_errors"], "hanging_per_100": rnd(hanging_rate, 2),
        "avg_king_zone_attacks": zone_avg, "avg_king_open_near": open_avg,
    }, ev))

    # 10. Opening repertoire ---------------------------------------------------
    op = by_phase["opening"]
    open_moves = op["moves"]
    open_acc = op["accuracy"] if op["accuracy"] is not None else q["accuracy"]
    open_w = op["weighted_per_100"]
    evals = [r["open_eval_user_pawns"] for r in an if r.get("open_eval_user_pawns") is not None]
    open_eval = mean(evals) if evals else 0.0
    U = o["breadth"]["unique_families"]
    div_score = clamp(100.0 - abs(U - 8) * 6.0, 20.0, 100.0)
    leaks = len(o["leaks"])
    score = clamp(
        0.40 * scale(open_acc, 50.0, 94.0)
        + 0.22 * clamp(100.0 - 2.5 * open_w, 4.0, 99.0)
        + 0.18 * scale(open_eval, -1.2, 1.2)
        + 0.10 * div_score + 10.0 - min(25.0, leaks * 5.0),
        4.0, 99.0)
    if open_moves < 8:
        score = 50.0 + (score - 50.0) * 0.5
    conf = clamp(0.2 + 0.8 * min(1.0, (open_moves + games_an * 2) / 120.0), 0.2, 1.0)
    leak_names = ", ".join(f"{x['family']} ({x['color']}, {x['games']}g)" for x in o["leaks"][:3])
    summary = (
        f"Opening accuracy is {_n(open_acc):.1f}% over {open_moves} moves ({open_w:.1f} weighted errors per 100). "
        f"Average evaluation after the opening is {open_eval:+.2f} pawns from your side. "
        f"You use {U} different opening families across {games_an} analyzed games"
        + (f"; flagged leaks: {leak_names}." if leaks else "; no opening family meets the leak threshold yet.")
    )
    ev = _examples(ups, lambda u: u["phase"] == "opening" and u["label"] in ("blunder", "mistake", "miss"),
                   lambda u: f"Opening slip in {u['opening_family']}: {u['san']} (best {u['best_san']})", limit=3, sort_key=lambda u: -u["delta_win"])
    skills.append(add("opening", "Opening Repertoire", "Opening", 0.8, score, conf, summary, {
        "opening_moves": open_moves, "opening_accuracy": rnd(open_acc, 2), "opening_weighted_per_100": open_w,
        "avg_eval_after_opening": rnd(open_eval, 2), "unique_families": U, "leaks": leaks,
        "breadth": o["breadth"],
    }, ev))

    # 11. Time management ------------------------------------------------------
    tp = tm["time_pressure"] if tm.get("available") else q["time_pressure"]
    if not tm.get("available"):
        score = 50.0
        conf = 0.1
        tstats = {"available": False}
        summary = "No clock annotations were available, so time management could not be scored."
    else:
        acc_t = tp["trouble"]["accuracy"]
        acc_n = tp["normal"]["accuracy"]
        t_moves = tp["trouble"]["moves"]
        tt_per100 = tm["timeout"]["per_100_games"]
        instant = tm["instant"]
        inst_acc = instant["accuracy"] if instant["moves"] >= 8 else acc_n
        normal_score = scale(acc_n, 50.0, 94.0) if acc_n is not None else 50.0
        pace_score = scale(acc_t, 45.0, 92.0) if (t_moves >= 8 and acc_t is not None) else normal_score
        flag_score = clamp(100.0 - tt_per100 * 6.0, 5.0, 99.0)
        instant_score = scale(inst_acc, 50.0, 94.0) if inst_acc is not None else normal_score
        score = clamp(0.30 * pace_score + 0.25 * flag_score + 0.25 * normal_score + 0.20 * instant_score, 4.0, 99.0)
        conf = clamp(0.25 + 0.75 * min(1.0, tm["clock_moves"] / 150.0), 0.2, 1.0)
        delta_txt = ""
        if tp.get("accuracy_delta") is not None:
            delta_txt = f" In time trouble accuracy is {acc_t:.1f}% vs {acc_n:.1f}% normally ({tp['accuracy_delta']:+.1f})."
        summary = (
            f"You average {_n(tm['think']['avg_spent']):.1f}s per move ({tm['instant_share']:.0f}% of moves in under 0.5s)."
            + delta_txt
            + f" You lost {tm['timeout']['losses_on_time']} games on time ({tm['timeout']['loss_share']:.0f}% of losses, "
              f"{tt_per100:.1f} per 100 games) and won {tm['timeout']['wins_on_time']} on time. "
              f"Accuracy on instant moves: {inst_acc:.1f}%." if inst_acc is not None else ""
        )
        tstats = {
            "available": True, "clock_moves": tm["clock_moves"], "avg_spent": tm["think"]["avg_spent"],
            "instant_share": tm["instant_share"], "accuracy_normal": acc_n, "accuracy_trouble": acc_t,
            "trouble_moves": t_moves, "trouble_share": tp["trouble_share"], "accuracy_delta_trouble": tp.get("accuracy_delta"),
            "instant_accuracy": inst_acc, "timeout_losses": tm["timeout"]["losses_on_time"],
            "timeout_loss_share": tm["timeout"]["loss_share"], "timeout_per_100": tt_per100,
            "flag_risk_share": tm["pace"]["flag_risk_share"],
        }
    ev = _examples(ups, lambda u: u["label"] in ("blunder", "mistake", "miss") and u["f"].get("time_trouble"),
                   lambda u: f"{u['san']} with {u['f'].get('clock', 0):.0f}s left ({u['label']}, best {u['best_san']})", limit=3, sort_key=lambda u: -u["delta_win"])
    skills.append(add("time_management", "Time Management", "Time", 0.8, score, conf, summary, tstats, ev))

    # 12. Consistency ----------------------------------------------------------
    accs = [r["accuracy_user"] for r in an if r.get("accuracy_user") is not None]
    m_acc = mean(accs) if accs else 0.0
    sd = std(accs) if len(accs) > 1 else 0.0
    if len(accs) >= 3:
        bad_share = sum(1 for a in accs if a < m_acc - 10.0) / len(accs)
        p10 = percentile(accs, 0.10)
    else:
        bad_share, p10 = 0.0, m_acc
    score = clamp(
        0.40 * scale_down(sd or 0.0, 3.0, 16.0)
        + 0.35 * clamp(100.0 - bad_share * 100.0 * 1.8, 4.0, 99.0)
        + 0.25 * scale(p10, 45.0, 88.0),
        4.0, 99.0)
    if len(accs) < 3:
        score = 50.0 + (score - 50.0) * (len(accs) / 3.0 * 0.6)
    conf = clamp(0.25 + 0.75 * min(1.0, len(accs) / 25.0), 0.2, 1.0)
    summary = (
        f"Your per-game accuracy averages {m_acc:.1f}% with a standard deviation of {sd:.1f}. "
        f"{100 * bad_share:.0f}% of games fall more than 10 points below your average, and your 10th-percentile game is {p10:.1f}%. "
        + ("Reducing the number of off-days would raise your rating faster than improving your best games." if bad_share > 0.15 else "Your level is fairly stable from game to game.")
    )
    ev = _examples(ups, lambda u: u["label"] == "blunder", lambda u: f"{u['san']} - cost {u['delta_win']:.0f}% win probability in a game you finished with {u['game_accuracy']:.0f}% accuracy", limit=3, sort_key=lambda u: -u["delta_win"])
    skills.append(add("consistency", "Consistency", "Mindset", 0.8, score, conf, summary, {
        "games": len(accs), "mean_accuracy": rnd(m_acc, 2), "std_accuracy": rnd(sd, 2),
        "bad_game_share": rnd(100.0 * bad_share, 1), "p10_accuracy": rnd(p10, 2),
    }, ev))

    # 13. Mental game / tilt resistance ----------------------------------------
    tilt = ps["tilt"]
    aw, al = tilt["after_win"], tilt["after_loss"]
    gap = tilt["accuracy_gap_loss_minus_win"]
    al_games = al["games"]
    pressure_acc = ps["risk"]["pressure_accuracy"] if ps["risk"].get("pressure_accuracy") is not None else q["accuracy"]
    tilt_score = scale(gap, -12.0, 5.0) if (gap is not None and al_games >= 2 and aw["games"] >= 2) else 50.0
    after_loss_score = scale(al["score_pct"], 15.0, 65.0) if al["score_pct"] is not None else 50.0
    pressure_score = scale(pressure_acc, 50.0, 92.0)
    score = clamp(0.40 * tilt_score + 0.30 * after_loss_score + 0.30 * pressure_score, 4.0, 99.0)
    if al_games < 2 or aw["games"] < 2:
        score = 50.0 + (score - 50.0) * 0.5
    conf = clamp(0.2 + 0.8 * min(1.0, (al_games + aw["games"] * 0.5) / 10.0), 0.2, 1.0)
    if al_games >= 1 and aw["games"] >= 1:
        gap_txt = f" ({gap:+.1f} accuracy points vs after wins)" if gap is not None else ""
        summary = (
            f"After a loss you score {_n(al['score_pct']):.0f}% with {_n(al['accuracy']):.1f}% accuracy{gap_txt}, compared with "
            f"{_n(aw['score_pct']):.0f}% and {_n(aw['accuracy']):.1f}% after a win. In tense, balanced positions (35-65% win chance) "
            f"your accuracy is {_n(pressure_acc):.1f}% over {ps['risk']['pressure_moves']} moves."
        )
    else:
        summary = f"Not enough consecutive games after wins and losses to measure tilt; accuracy in tense positions is {_n(pressure_acc):.1f}%."
    ev = _examples(ups, lambda u: u["label"] in ("blunder", "mistake", "miss") and 35 <= u["win_before"] <= 65,
                   lambda u: f"Tense moment: {u['san']} at {u['win_before']:.0f}% win chance - best {u['best_san']}", limit=3, sort_key=lambda u: -u["delta_win"])
    skills.append(add("mental", "Tilt Resistance", "Mindset", 0.7, score, conf, summary, {
        "after_win": aw, "after_loss": al, "after_draw": tilt["after_draw"], "baseline": tilt["baseline"],
        "accuracy_gap_loss_minus_win": gap, "score_gap_loss_minus_win": tilt.get("score_gap_loss_minus_win"),
        "pressure_accuracy": rnd(pressure_acc, 2), "pressure_moves": ps["risk"]["pressure_moves"],
        "after_sloppy_game": tilt.get("after_sloppy_game"),
    }, ev))

    # 14. Adaptability ----------------------------------------------------------
    buckets = res["by_rating_diff"]

    def _combine(bs: list[dict]) -> dict:
        gs = sum(b["games"] for b in bs)
        if not gs:
            return {"games": 0, "score_pct": None, "accuracy": None, "expected_score_pct": None}
        score_sum = sum((b["score_pct"] or 0.0) * b["games"] for b in bs)
        acc_items = [(b["accuracy"], b["games"]) for b in bs if b.get("accuracy") is not None]
        acc_g = sum(g for _, g in acc_items)
        exp_items = [(b["expected_score_pct"], b["games"]) for b in bs if b.get("expected_score_pct") is not None]
        exp_g = sum(g for _, g in exp_items)
        return {
            "games": gs, "score_pct": rnd(score_sum / gs, 1),
            "accuracy": rnd(sum(a * g for a, g in acc_items) / acc_g, 2) if acc_g else None,
            "expected_score_pct": rnd(sum(a * g for a, g in exp_items) / exp_g, 1) if exp_g else None,
        }
    higher_opp = _combine(buckets[0:2])  # user is lower rated
    lower_opp = _combine(buckets[3:5])   # user is higher rated
    tcs = res["by_time_class"]
    tc_accs = [d["accuracy"] for d in tcs.values() if d.get("accuracy") is not None and d["games"] >= 5]
    acc_range = (max(tc_accs) - min(tc_accs)) if len(tc_accs) >= 2 else None
    wc = res["by_color"]["white"]["accuracy"]
    bc = res["by_color"]["black"]["accuracy"]
    color_bal = abs(wc - bc) if (wc is not None and bc is not None) else None
    parts = []
    conf_parts = []
    if higher_opp["games"] >= 3:
        parts.append(0.35 * scale(higher_opp["score_pct"], 15.0, 65.0))
        parts.append(0.25 * scale(higher_opp["accuracy"], 55.0, 90.0))
        conf_parts.append(min(1.0, higher_opp["games"] / 12.0))
    else:
        parts.extend([0.35 * 50.0, 0.25 * 50.0])
    if lower_opp["games"] >= 3:
        parts.append(0.20 * scale(lower_opp["score_pct"], 35.0, 85.0))
        conf_parts.append(min(1.0, lower_opp["games"] / 12.0))
    else:
        parts.append(0.20 * 50.0)
    form_pen = 0.0
    if acc_range is not None:
        form_pen += acc_range * 2.5
    if color_bal is not None:
        form_pen += color_bal * 2.0
    if acc_range is not None or color_bal is not None:
        parts.append(0.20 * clamp(100.0 - form_pen, 4.0, 99.0))
        conf_parts.append(0.7)
    else:
        parts.append(0.20 * 50.0)
    score = clamp(sum(parts), 4.0, 99.0)
    conf = clamp(0.2 + 0.6 * (mean(conf_parts) or 0.3), 0.2, 1.0)
    fmt_txt = []
    if higher_opp["games"]:
        fmt_txt.append(f"against higher-rated opponents you score {_n(higher_opp['score_pct']):.0f}% at {_n(higher_opp['accuracy']):.1f}% accuracy ({higher_opp['games']} games)")
    if lower_opp["games"]:
        fmt_txt.append(f"against lower-rated opponents you score {_n(lower_opp['score_pct']):.0f}% ({lower_opp['games']} games)")
    if acc_range is not None:
        fmt_txt.append(f"accuracy varies by {acc_range:.1f} points across time formats")
    summary = "Adaptability: " + ("; ".join(fmt_txt) if fmt_txt else "not enough games across rating groups to compare") + "."
    ev = _examples(ups, lambda u: u["label"] in ("blunder", "mistake", "miss") and u["opp_diff"] is not None and u["opp_diff"] <= -50,
                   lambda u: f"vs higher-rated {u['opp_username']} ({u['opp_rating']}): {u['san']} - best {u['best_san']}", limit=3, sort_key=lambda u: -u["delta_win"])
    skills.append(add("adaptability", "Adaptability", "Mindset", 0.6, score, conf, summary, {
        "vs_higher_rated": higher_opp, "vs_lower_rated": lower_opp, "accuracy_range_across_formats": rnd(acc_range, 2),
        "color_balance_gap": rnd(color_bal, 2),
    }, ev))

    # 15. Focus & endurance ------------------------------------------------------
    late_ups = [u for u in ups if u["move_num"] >= 31]
    early_ups = [u for u in ups if u["move_num"] <= 12]
    lg = _grp(late_ups)
    egp = _grp(early_ups)
    late_moves = len(late_ups)
    late_acc = lg["accuracy"] if lg["accuracy"] is not None else q["accuracy"]
    early_acc = egp["accuracy"] if egp["accuracy"] is not None else q["accuracy"]
    fade = (late_acc - early_acc) if late_moves >= 8 else None
    sess = ps["sessions"]
    sdelta = sess.get("fatigue_delta")
    longs = eg["long_games"]
    long_score = longs["score_pct"]
    score = (
        0.35 * scale(late_acc, 50.0, 92.0)
        + 0.25 * (scale(fade, -10.0, 4.0) if fade is not None else 50.0)
        + 0.20 * (scale(sdelta, -10.0, 3.0) if sdelta is not None else 50.0)
        + 0.20 * (scale(long_score, 20.0, 75.0) if long_score is not None else 50.0)
    )
    score = clamp(score, 4.0, 99.0)
    if late_moves < 8:
        score = 50.0 + (score - 50.0) * 0.55
    conf = clamp(0.2 + 0.8 * min(1.0, (late_moves + (sess.get("count") or 0) * 3) / 80.0), 0.2, 1.0)
    fade_txt = f" ({fade:+.1f} points vs moves 1-12)" if fade is not None else ""
    sess_txt = f" Performance drops {abs(sdelta):.1f} accuracy points in games 4+ of a session." if (sdelta is not None and sdelta < 0) else (
        f" Accuracy holds up in later games of a session ({sdelta:+.1f})." if sdelta is not None else "")
    long_txt = f" In games lasting 60+ plies you scored {long_score:.0f}% over {longs['games']} games." if long_score is not None else ""
    summary = (
        f"Accuracy from move 31 onward is {late_acc:.1f}% over {late_moves} moves{fade_txt}.{sess_txt}{long_txt}"
        if late_moves >= 8 else f"Only {late_moves} moves after move 30 were available; focus and endurance could not be measured reliably."
    )
    ev = _examples(ups, lambda u: u["label"] in ("blunder", "mistake", "miss") and u["move_num"] >= 31,
                   lambda u: f"Late slip on move {u['move_num']}: {u['san']} - best {u['best_san']}", limit=3, sort_key=lambda u: -u["delta_win"])
    skills.append(add("endurance", "Focus & Endurance", "Mindset", 0.7, score, conf, summary, {
        "late_moves": late_moves, "late_accuracy": rnd(late_acc, 2), "early_accuracy": rnd(early_acc, 2),
        "fade": rnd(fade, 2), "session_fatigue_delta": sdelta, "long_game_score_pct": long_score,
        "long_games": longs["games"],
    }, ev))

    # Shrink skills with very low confidence slightly toward the mean so the
    # model does not over-react to tiny samples.
    for s in skills:
        if s["confidence"] < 0.3 and s["id"] not in ("time_management", "endgame"):
            pull = (0.3 - s["confidence"]) * 1.5
            s["score"] = round(clamp(s["score"] + (50.0 - s["score"]) * pull, 1.0, 100.0), 1)
            s["grade"], s["grade_label"] = grade_for(s["score"])
    return skills


# ----------------------------------------------------------------------------
# Playstyle dimensions & archetype
# ----------------------------------------------------------------------------
def _build_playstyle(core: dict, skills: list[dict], overview_facts: dict) -> dict:
    sk = {s["id"]: s["score"] for s in skills}
    ft = core["features"] or {}
    ps = core["psych"]
    tm = core["time"]
    q = core["quality"]
    t = core["tactics"]
    ups = core["ups"]
    mr = ft.get("move_rates", {}) if ft else {}
    instant_share = tm.get("instant_share", 0.0) if tm.get("available") else 0.0
    early_q = ps["risk"]["early_queen_game_share"]
    vol = ps["risk"]["avg_eval_volatility"] or 0.0
    tactical_share = t["tactical_error_share"]
    dims = []

    def dim(name, score, desc, reads):
        dims.append({"name": name, "score": round(clamp(score, 0.0, 100.0), 1), "desc": desc, "reads": reads})

    dim("Tactics", 0.5 * sk["tactical_vigilance"] + 0.5 * sk["tactical_opportunism"],
        "Spotting and avoiding tactical shots, punishing opponent errors.", [
            f"{q['rates']['blunder']:.1f} blunders / 100 moves",
            f"{100 * (t['opp_punish_rate'] or 0):.0f}% of opponent errors punished" if t["opp_errors_faced"] else "no opponent errors tracked",
        ])
    dim("Calculation", 0.6 * sk["calculation"] + 0.4 * sk["endurance"], "Depth and accuracy in complex, forcing positions.",
        [f"sharp-position accuracy {sk['calculation']:.0f}/100"])
    dim("Attack", sk["attacking_flair"], "Checks, sacrifices and forcing play against the king.",
        [f"{mr.get('check', 0):.1f}% checking moves", f"{t['sacrifices_count']} sacrifices"])
    dim("Defense", 0.55 * sk["defensive_resourcefulness"] + 0.45 * sk["king_safety"], "Resourcefulness when worse and care for king safety.",
        [f"defensive score {sk['defensive_resourcefulness']:.0f}", f"king safety {sk['king_safety']:.0f}"])
    dim("Conversion", sk["conversion"], "Turning winning positions into wins.", [f"{t['missed_wins_count']} missed wins"])
    dim("Endgame", sk["endgame"], "Technique in simplified positions.", [(f"{core['endgames']['overall']['moves']} endgame moves")])
    dim("Positional", sk["positional"], "Pawn structure, piece activity, space and prophylaxis.", [f"structure index {core['structure_index']:.0f}"])
    dim("Openings", sk["opening"], "Repertoire quality, opening accuracy and diversity.",
        [f"{core['openings']['breadth']['unique_families']} opening families", f"{len(core['openings']['leaks'])} flagged leaks"])
    dim("Time Composure", sk["time_management"], "Clock usage and accuracy under time pressure.",
        [f"{tm['timeout']['losses_on_time']} losses on time" if tm.get("available") else "no clock data"])
    dim("Consistency", 0.5 * sk["consistency"] + 0.3 * sk["mental"] + 0.2 * sk["endurance"], "Stable level across games, sessions and emotions.",
        [f"per-game accuracy std {q['accuracy_distribution'].get('std') or 0:.1f}" if q["accuracy_distribution"] else "n/a"])
    dim("Risk Appetite", 0.40 * scale(vol, 14.0, 34.0) + 0.30 * scale(0.5 * t["sacrifice_rate"] + 0.5 * t["sound_sacrifice_rate"], 0.0, 2.0)
        + 0.30 * scale(early_q, 0.0, 30.0),
        "Willingness to enter sharp, volatile positions (higher = more risk).",
        [f"eval volatility {vol:.1f}", f"early queen in {early_q:.0f}% of games", f"{t['sacrifices_count']} sacrifices"])
    dim("Speed", scale(instant_share, 8.0, 80.0), "How quickly you move (higher = faster play).",
        [f"{instant_share:.0f}% of moves under 0.5s"])
    dim("Adaptability", sk["adaptability"], "Performance across colours, time controls and opponent strength.", [f"adaptability {sk['adaptability']:.0f}/100"])

    d = {x["name"]: x["score"] for x in dims}
    # Archetype: ordered rules, first match wins.
    if d["Time Composure"] >= 58 and d["Speed"] >= 62 and d["Risk Appetite"] >= 45:
        archetype = "Bullet Blitzer"
        desc = ("You thrive in fast, high-volatility games: you move quickly, embrace complications, and your results hold up "
                "surprisingly well when the clock runs down. The risk is that speed becomes a habit in slower games - "
                "your biggest rating gains will come from adding a short blunder-check pause before critical moves.")
    elif d["Attack"] >= 60 and d["Tactics"] >= 55:
        archetype = "Attacking Tactician"
        desc = ("You are at your best when the position is sharp: you look for checks, sacrifices and tactical motifs, "
                "and you punish opponent errors aggressively. Tighten your blunder-check and conversion habits and the "
                "same aggression will convert into a steadier score.")
    elif d["Positional"] >= 60 and d["Risk Appetite"] <= 50:
        archetype = "Positional Grinder"
        desc = ("You prefer structure over fireworks: pawns stay healthy, pieces are developed, and you outplay opponents "
                "slowly. Add a sharper tactical edge - especially checking your own king safety - to convert solid "
                "positions into wins.")
    elif d["Endgame"] >= 60:
        archetype = "Endgame Specialist"
        desc = ("You handle simplified positions better than most players at your level. Steer games toward clean, "
                "simplified structures when you are ahead, and keep sharpening your tactics so you arrive in the endgame "
                "with an advantage.")
    elif d["Defense"] >= 58 and d["Attack"] < 52:
        archetype = "Resilient Defender"
        desc = ("You are hard to put away: even in worse positions you keep finding resources, and your king is usually "
                "safe. The next step is proactive play - look for forcing moves and punishing opponent errors earlier "
                "instead of only reacting.")
    elif d["Openings"] >= 60:
        archetype = "Opening Theorist"
        desc = ("Your openings are a real weapon: you reach playable or better positions consistently and you know "
                "your lines. Keep the repertoire tidy and make sure the middle-game plans match your openings.")
    elif d["Consistency"] >= 58:
        archetype = "Steady Performer"
        desc = ("Your level barely fluctuates: few disaster games, a reliable baseline, and opponents have to earn "
                "every point. Raising your ceiling with sharper tactics and conversion will lift the whole baseline.")
    elif d["Risk Appetite"] >= 58:
        archetype = "Tactical Scrambler"
        desc = ("You enjoy messy, sharp positions with sacrifices and early attacks. That gives you chances against "
                "stronger players, but taming the blunder rate and learning to convert winning positions will turn "
                "chaos into points.")
    else:
        archetype = "Developing Club Player"
        desc = ("You have a balanced base to build on: no single phase is drastically behind, and your results are "
                "driven mostly by avoidable one-move errors. A focused tactical-vigilance habit is the fastest way "
                "to move up.")
    return {
        "dimensions": dims, "archetype": archetype, "archetype_desc": desc,
        "signature": sorted(dims, key=lambda x: -x["score"])[:3],
    }


# ----------------------------------------------------------------------------
# Training plan & narrative
# ----------------------------------------------------------------------------
def _targets_for_skill(s: dict, core: dict) -> str:
    st = s["stats"]
    sid = s["id"]
    if sid == "tactical_vigilance":
        return f"Cut weighted errors from {st['weighted_per_100']:.1f} to <= {max(4.0, st['weighted_per_100'] * 0.75):.1f} per 100 moves and blunders from {st['blunder_per_100']:.1f} to <= {max(1.0, st['blunder_per_100'] * 0.6):.1f} per 100."
    if sid == "tactical_opportunism":
        pr = st.get("punish_rate")
        return f"Punish at least 70% of clear opponent errors (currently {100 * (pr or 0):.0f}% of {st.get('opp_errors_faced', 0)}) and convert missed wins."
    if sid == "calculation":
        return f"Raise sharp-position accuracy from {st.get('sharp_accuracy') or 0:.1f}% by 6 points and collect at least one brilliancy-worthy find per 10 games."
    if sid == "attacking_flair":
        return "Create at least one calculated, sound sacrifice or mating attack every few games without increasing blunder rate."
    if sid == "defensive_resourcefulness":
        return f"Save at least 25% of losing positions (currently {st.get('saved', 0)}/{st.get('reached_losing', 0)}) and keep accuracy when worse above 70%."
    if sid == "conversion":
        return f"Convert {100 * (st.get('conversion_rate') or 0):.0f}% -> >= 85% of winning positions and halve the points dropped from winning ({st.get('points_dropped', 0)} pts lost)."
    if sid == "endgame":
        return f"Raise endgame accuracy from {st.get('accuracy') or 0:.1f}% to >= {min(92.0, (st.get('accuracy') or 0) + 6):.0f}% and score 60%+ in games reaching an endgame."
    if sid == "positional":
        return f"Improve structure index from {st.get('structure_index', 0):.0f} to >= {min(80.0, (st.get('structure_index', 0)) + 12):.0f} and keep quiet-move accuracy above 85%."
    if sid == "king_safety":
        return f"Castle by move 10 in 85%+ of games (now {st.get('castled_share_late', 0):.0f}%) and cut hanging-piece errors below 1 per 100 moves."
    if sid == "opening":
        leaks = core["openings"]["leaks"]
        lt = f" Fix the leakiest line: {leaks[0]['family']} ({leaks[0]['color']})." if leaks else ""
        return f"Raise opening accuracy from {st.get('opening_accuracy') or 0:.1f}% to {min(94.0, (st.get('opening_accuracy') or 0) + 5):.0f}% and keep average opening evaluation above 0.00.{lt}"
    if sid == "time_management":
        return f"Cut losses on time from {st.get('timeout_losses', 0)} to 0-1 and keep the time-trouble accuracy drop under 5 points."
    if sid == "consistency":
        return f"Reduce per-game accuracy std from {st.get('std_accuracy') or 0:.1f} to <= 8 and cut games 10+ points below average to under 10%."
    if sid == "mental":
        return "Make accuracy after a loss within 2 points of accuracy after a win, and keep tense-position accuracy above 80%."
    if sid == "adaptability":
        return "Win 40%+ against higher-rated opponents and keep the accuracy gap across time formats and colours under 5 points."
    if sid == "endurance":
        return f"Keep accuracy after move 30 within 3 points of your opening accuracy (currently {(st.get('fade') or 0):+.1f} fade)."
    return "Keep improving steadily."


def _why_for_skill(s: dict, core: dict) -> str:
    st = s["stats"]
    sid = s["id"]
    if sid == "tactical_vigilance":
        return f"{st['blunder_per_100']:.1f} blunders and {st['mistake_miss_per_100']:.1f} mistakes/misses per 100 moves directly cost games; it is the single biggest driver of your results."
    if sid == "tactical_opportunism":
        return f"Opponents hand you {st.get('opp_errors_faced', 0)} clear errors in this sample; you only converted {st.get('opp_errors_exploited', 0)} of them, and missed {st.get('missed_wins', 0)} wins / {st.get('missed_mates', 0)} mates."
    if sid == "calculation":
        return f"Your accuracy drops to {st.get('sharp_accuracy') or 0:.1f}% in balanced sharp positions; deeper concrete calculation turns those positions into wins."
    if sid == "attacking_flair":
        return "More forcing, well-calculated attacking play creates extra winning chances, especially against lower-rated opponents."
    if sid == "defensive_resourcefulness":
        return f"You reached losing positions in {st.get('reached_losing', 0)} games and saved {st.get('saved', 0)}; even one extra save every few games is free rating."
    if sid == "conversion":
        return f"You reached winning positions in {st.get('reached_winning', 0)} games and dropped {st.get('points_dropped', 0)} points from them - the most expensive leak in chess."
    if sid == "endgame":
        return f"Endgames are {st.get('share', 0):.1f}% of your moves; technique there decides many close games."
    if sid == "positional":
        return f"Your structure index is {st.get('structure_index', 0):.0f}/100 and quiet moves average {st.get('quiet_accuracy') or 0:.1f}% accuracy."
    if sid == "king_safety":
        return f"{st.get('hanging_errors', 0)} of your errors involved hanging pieces or back-rank/mate threats; a 3-second safety scan prevents most of them."
    if sid == "opening":
        leaks = core["openings"]["leaks"]
        ltxt = f" Flagged opening leaks: {', '.join(x['family'] for x in leaks[:3])}." if leaks else ""
        return f"Opening moves are {st.get('opening_moves', 0)} of your moves; consistency here sets up every middlegame.{ltxt}"
    if sid == "time_management":
        return f"You lost {st.get('timeout_losses', 0)} games on time and your accuracy changes by {(st.get('accuracy_delta_trouble') or 0):+.1f} points in time trouble."
    if sid == "consistency":
        return f"Your accuracy standard deviation is {st.get('std_accuracy') or 0:.1f} with {st.get('bad_game_share', 0):.0f}% of games 10+ points below average."
    if sid == "mental":
        gap = st.get("accuracy_gap_loss_minus_win")
        return f"After a loss you score {st['after_loss'].get('score_pct') or 0:.0f}% and average {st['after_loss'].get('accuracy') or 0:.1f}% accuracy" + (f" ({gap:+.1f} vs after wins)." if gap is not None else ".")
    if sid == "adaptability":
        h = st.get("vs_higher_rated", {})
        return f"Against higher-rated opponents you score {h.get('score_pct') or 0:.0f}% over {h.get('games', 0)} games; adapting your style protects rating points."
    if sid == "endurance":
        return f"Accuracy after move 30 is {st.get('late_accuracy') or 0:.1f}% and changes by {(st.get('fade') or 0):+.1f} points compared to the opening."
    return s["summary"]


def _build_training_plan(skills: list[dict], core: dict, overview: dict) -> dict:
    o = core["openings"]
    t = core["tactics"]
    tm = core["time"]
    q = core["quality"]

    # Priority score: low skill score, high weight, decent confidence.
    ranked = sorted(skills, key=lambda s: -((100.0 - s["score"]) * s["weight"] * (0.55 + 0.45 * s["confidence"])))
    chosen = ranked[:5]
    # Make sure tactical vigilance and opening/conversion are represented when weak.
    priorities = []
    for i, s in enumerate(chosen, start=1):
        priorities.append({
            "rank": i, "skill_id": s["id"], "skill": s["name"], "category": s["category"],
            "score": s["score"], "grade": s["grade"], "confidence": s["confidence"],
            "title": f"Priority {i}: {s['name']} ({s['score']:.0f}/100)",
            "why": _why_for_skill(s, core), "target": _targets_for_skill(s, core),
            "drills": s["drills"], "advice": s["advice"], "evidence": s["evidence"][:2],
        })

    # Weekly schedule driven by the priorities and data.
    top_themes = [th["theme"] for th in t["themes"][:3]] or ["hanging pieces", "forks"]
    leaks = o["leaks"]
    leak_txt = f"{leaks[0]['family']} ({leaks[0]['color']})" if leaks else "your most frequent opening"
    top_ids = [p["skill_id"] for p in priorities]
    week = [
        {
            "day": "Day 1", "focus": "Tactics from your own games", "minutes": 25,
            "tasks": [
                f"Solve 12 puzzles from your Puzzle Deck, focusing on: {', '.join(top_themes[:2])}.",
                "Before every puzzle move, say 'checks, captures, threats' and check your own king and loose pieces.",
                "Log every puzzle you miss and name the motif.",
            ],
        },
        {
            "day": "Day 2", "focus": "Opening repair", "minutes": 25,
            "tasks": [
                f"Review 3 games in {leak_txt}; find the first move that broke opening principles.",
                "Prepare a 4-6 move response against the main line you face; play it in your next games.",
                "Check that you castle by move 10 in every game today.",
            ],
        },
        {
            "day": "Day 3", "focus": "Conversion & endgames", "minutes": 30,
            "tasks": [
                "Replay the first two blown wins from the Conversion panel and find the move that kept the win.",
                "Practice 3 basic endings for 10 minutes: king+pawn, rook ending, and passed-pawn races.",
                "Play 2 slow games (10+ min) and pause 5 seconds before every move once you are ahead.",
            ],
        },
        {
            "day": "Day 4", "focus": "Defence & king safety", "minutes": 20,
            "tasks": [
                "Review your 3 worst blunders; for each, write the check you should have done before moving.",
                "Play 3 games with the rule: no piece left undefended without a concrete reason.",
                "After each game, count how many loose pieces you had before your errors.",
            ],
        },
        {
            "day": "Day 5", "focus": "Time management", "minutes": 20,
            "tasks": [
                "Play 3 games with a clock rule: no move under 2 seconds in the first 10 moves, and keep 30% of your time for the ending.",
                "In one game, deliberately slow down when you are winning.",
                "Note any move where you spent more than 20% of your clock.",
            ],
        },
        {
            "day": "Day 6", "focus": "Calculation & pattern day", "minutes": 30,
            "tasks": [
                f"Spend 15 minutes calculating 4 sharp positions from your games without moving pieces; write the full variation.",
                "Solve 10 puzzles themed around your top motif: " + top_themes[0] + ".",
                "Play 2 unrated games trying to create one sound sacrifice or forcing attack you calculated.",
            ],
        },
        {
            "day": "Day 7", "focus": "Review & play for joy", "minutes": 30,
            "tasks": [
                "Review your week: which priority improved, which error repeated?",
                "Play 3-5 games in your favourite time control with no rating pressure.",
                "Update your one-line pre-game checklist (develop, castle, scan threats, watch your clock).",
            ],
        },
    ]

    milestones = []
    for p in priorities[:3]:
        milestones.append(p["target"])
    if tm.get("available"):
        milestones.append(f"Play 10 games with 0 losses on time (currently {tm['timeout']['losses_on_time']} in {len(core['rows'])} games).")
    milestones.append("Play one full session (4+ games) where your last game is at least as accurate as your first.")

    return {
        "headline": "A focused 7-day training loop built from your own games",
        "priorities": priorities,
        "weekly_plan": week,
        "milestones": milestones,
        "principles": [
            "Every move: check opponent checks, captures and threats before choosing.",
            "When winning: simplify, trade pieces, keep checking threats.",
            "After every game: find the first real mistake before starting the next one.",
        ],
    }


# ----------------------------------------------------------------------------
# Entry point
# ----------------------------------------------------------------------------
def build_skill_model(username: str, core: dict, meta: dict) -> dict:
    skills = _build_skills(core)
    sk_by_id = {s["id"]: s for s in skills}
    wsum = sum(s["weight"] for s in skills)
    index = round(sum(s["score"] * s["weight"] for s in skills) / wsum, 1)
    g, gl = grade_for(index)

    q = core["quality"]
    res = core["results"]
    ov = res["overall"]
    summ = ov["summary"]
    perf = ov["performance"]
    ratings = ov["ratings"]
    cv = core["conversion"]
    o = core["openings"]
    t = core["tactics"]
    tm = core["time"]
    ps = core["psych"]

    # Playstyle needs skill scores; overview needs archetype.
    facts = {"index": index, "grade": g, "games": summ["games"]}
    playstyle = _build_playstyle(core, skills, facts)
    archetype = playstyle["archetype"]

    strengths = sorted([s for s in skills if s["confidence"] >= 0.25], key=lambda s: -s["score"])[:4]
    weaknesses = sorted([s for s in skills if s["confidence"] >= 0.25], key=lambda s: s["score"])[:4]

    primary = res["primary_time_class"]
    pt = res["by_time_class"].get(primary, {}) if primary else {}
    # Ratings in the overview refer to the player's primary time control
    # (mixing bullet and rapid ratings into one start/end/peak is meaningless).
    if pt and pt.get("start") is not None:
        ratings = {"start": pt.get("start"), "end": pt.get("end"), "peak": pt.get("peak"), "low": pt.get("low"), "change": pt.get("change")}
    by_tc = []
    for tc, d in sorted(res["by_time_class"].items(), key=lambda kv: -kv[1]["games"]):
        by_tc.append({
            "time_class": tc, "games": d["games"], "wins": d["wins"], "draws": d["draws"], "losses": d["losses"],
            "score_pct": d["score_pct"], "accuracy": d["accuracy"], "expected_score_pct": d.get("expected_score_pct"),
            "performance_rating": d.get("performance_rating"), "avg_opp_rating": d.get("avg_opp_rating"),
            "start": d.get("start"), "end": d.get("end"), "peak": d.get("peak"), "change": d.get("change"),
        })

    # ---------- Narrative summary ------------------------------------------
    date_txt = f"from {meta['date_from']} to {meta['date_to']}" if meta.get("date_from") else ""
    p1 = (
        f"{username} played {summ['games']} rated-standard games {date_txt}: {summ['wins']}W / {summ['draws']}D / {summ['losses']}L "
        f"({summ['score_pct']:.0f}% score). Against an average opponent rating of {perf.get('avg_opp_rating') or 0:.0f}, "
        f"that is a performance of about {perf.get('performance_rating') or 0:.0f} and {'+' if (perf.get('luck_delta') or 0) >= 0 else ''}{perf.get('luck_delta') or 0:.0f} points "
        f"relative to rating expectation. Move accuracy is {_n(q['accuracy']):.1f}% (opponents {_n(q['opp_accuracy']):.1f}%) with an average loss of "
        f"{_n(q['acpl']):.0f} centipawns per move. The overall ChessScope Index is {index:.0f}/100 ({g} - {gl}), and the playstyle archetype is '{archetype}'."
    )
    leak_skill = weaknesses[0]
    p2 = (
        f"How games are decided: {q['rates']['blunder']:.1f} blunders, {q['rates']['mistake'] + q['rates']['miss']:.1f} mistakes/misses and "
        f"{q['rates']['inaccuracy']:.1f} inaccuracies per 100 moves ({t['major_error_count']} major errors in this sample). "
        f"The most common error theme is '{t['themes'][0]['theme']}' ({t['themes'][0]['count']} occurrences)" if t["themes"] else "No recurring error themes were detected yet"
    )
    p2 += (
        f". Conversion: {cv['converted']}/{cv['reached_winning']} winning positions converted "
        f"({100 * (cv['conversion_rate'] or 0):.0f}%), {cv['points_dropped_from_winning']} points dropped from winning positions, "
        f"while {cv['comebacks']} comebacks and {cv['draws_from_losing']} saved draws came from losing positions. "
        f"Your biggest measured weakness is {leak_skill['name']} ({leak_skill['score']:.0f}/100)."
    )
    op = q["by_phase"]["opening"]
    mid = q["by_phase"]["middlegame"]
    egp = q["by_phase"]["endgame"]
    open_eval = sk_by_id["opening"]["stats"].get("avg_eval_after_opening", 0.0)
    p3 = (
        f"Phase profile: opening {_n(op['accuracy']):.1f}% accuracy over {op['moves']} moves with an average evaluation of {open_eval:+.2f} pawns after the opening, "
        f"middlegame {_n(mid['accuracy']):.1f}% over {mid['moves']} moves, endgame {_n(egp['accuracy']):.1f}% over {egp['moves']} moves. "
        f"You faced {o['breadth']['unique_families']} different opening families"
    )
    if o["leaks"]:
        p3 += f", and the leakiest lines are " + ", ".join(f"{x['family']} as {x['color']} ({x['score_pct']:.0f}% in {x['games']} games)" for x in o["leaks"][:3])
    p3 += "."
    if tm.get("available"):
        tp = tm["time_pressure"]
        delta = tp.get("accuracy_delta")
        p3 += (
            f" On the clock you average {_n(tm['think']['avg_spent']):.1f}s per move; accuracy in time trouble is {_n(tp['trouble']['accuracy']):.1f}%"
            + (f" ({delta:+.1f} vs normal)" if delta is not None else "")
            + f", and {tm['timeout']['losses_on_time']} of your {summ['losses']} losses came on time."
        )
    if ps["tilt"].get("accuracy_gap_loss_minus_win") is not None:
        tg = ps["tilt"]["accuracy_gap_loss_minus_win"]
        p3 += f" After a loss your accuracy changes by {tg:+.1f} points compared with games after a win."
    top_themes = ", ".join(f"{th['theme']} ({th['count']})" for th in t["themes"][:4]) if t["themes"] else "none yet"
    p4 = (
        f"Where to focus next: {', '.join(s['name'] for s in weaknesses[:3])}. "
        f"The data says the highest-leverage habit is a disciplined blunder check (checks, captures, threats, loose pieces) before every move, "
        f"combined with a small repeatable opening repertoire and a conversion rule when ahead. "
        f"Recurring error themes to drill: {top_themes}."
    )
    headline_bits = [
        f"{archetype}", f"Index {index:.0f}/100 ({g})",
        f"{summ['score_pct']:.0f}% score in {summ['games']} games",
        f"{_n(q['accuracy']):.1f}% accuracy",
    ]
    if primary:
        headline_bits.append(f"{primary}: {pt.get('start')} -> {pt.get('end')} (peak {pt.get('peak')})")
    headline = " | ".join(str(x) for x in headline_bits if x)

    signals = []
    if cv["blown_wins"]:
        signals.append({"kind": "leak", "title": "Blown wins", "detail": f"{cv['blown_wins']} games reached >=80% win probability but were not won ({cv['points_dropped_from_winning']} points dropped)."})
    if o["leaks"]:
        signals.append({"kind": "leak", "title": "Opening leaks", "detail": ", ".join(f"{x['family']} ({x['color']}, {x['games']}g, {x['score_pct']:.0f}%)" for x in o["leaks"][:3])})
    if tm.get("available") and tm["timeout"]["losses_on_time"] > 0:
        signals.append({"kind": "leak", "title": "Clock", "detail": f"{tm['timeout']['losses_on_time']} losses on time ({tm['timeout']['loss_share']:.0f}% of losses); time-trouble accuracy delta {tm['time_pressure'].get('accuracy_delta')}."})
    if t["themes"]:
        signals.append({"kind": "pattern", "title": "Top error theme", "detail": f"{t['themes'][0]['theme']} - {t['themes'][0]['count']} times (avg {t['themes'][0]['avg_loss_win']:.0f}% win probability lost)."})
    if strengths:
        s0 = strengths[0]
        signals.append({"kind": "strength", "title": "Strongest skill", "detail": f"{s0['name']} ({s0['score']:.0f}/100, {s0['grade']})."})
    if t["great_count"] + t["brilliant_count"] > 0:
        signals.append({"kind": "strength", "title": "Tactical highlights", "detail": f"{t['great_count']} great and {t['brilliant_count']} brilliant moves found."})
    if cv["comebacks"] or cv["saved"]:
        signals.append({"kind": "strength", "title": "Fighting spirit", "detail": f"{cv['comebacks']} comebacks and {cv['saved'] - cv['comebacks']} draws saved from losing positions."})

    overview = {
        "games": summ["games"], "wins": summ["wins"], "draws": summ["draws"], "losses": summ["losses"],
        "score_pct": summ["score_pct"], "score": rnd(summ["wins"] + 0.5 * summ["draws"], 1),
        "accuracy": q["accuracy"], "accuracy_opp": q["opp_accuracy"], "accuracy_diff": rnd((q["accuracy"] or 0) - (q["opp_accuracy"] or 0), 2) if q["opp_accuracy"] is not None else None,
        "acpl": q["acpl"], "acpl_opp": q["opp_acpl"],
        "avg_opp_rating": perf.get("avg_opp_rating"), "avg_user_rating": perf.get("avg_user_rating"),
        "performance_rating": perf.get("performance_rating"),
        "estimated_rating": q.get("est_rating"), "estimated_rating_opp": q.get("est_rating_opp"),
        "expected_score_pct": perf.get("expected_score_pct"), "actual_score_pct": perf.get("actual_score_pct"),
        "luck_delta": perf.get("luck_delta"),
        "ratings": ratings, "primary_time_class": primary,
        "by_time_class": by_tc,
        "by_color": {c: {"games": d["games"], "score_pct": d["score_pct"], "accuracy": d["accuracy"], "wins": d["wins"], "draws": d["draws"], "losses": d["losses"]} for c, d in res["by_color"].items()},
        "skill_index": index, "grade": g, "grade_label": gl,
        "archetype": archetype, "archetype_desc": playstyle["archetype_desc"],
        "headline": headline,
        "summary_paragraphs": [p1, p2, p3, p4],
        "strengths": [{"id": s["id"], "name": s["name"], "score": s["score"], "grade": s["grade"], "summary": s["summary"]} for s in strengths],
        "weaknesses": [{"id": s["id"], "name": s["name"], "score": s["score"], "grade": s["grade"], "summary": s["summary"]} for s in weaknesses],
        "signals": signals,
        "games_analyzed": meta["games_analyzed"], "games_selected": meta["games_selected"],
        "analysis_coverage": meta["analysis_coverage"], "filter_label": meta["filter_label"],
        "date_from": meta["date_from"], "date_to": meta["date_to"],
        "user_moves_analyzed": meta["user_moves_analyzed"],
    }

    radar_groups = [
        ("Tactics", ["tactical_vigilance", "tactical_opportunism"]),
        ("Calculation", ["calculation"]),
        ("Attack", ["attacking_flair"]),
        ("Defense", ["defensive_resourcefulness", "king_safety"]),
        ("Conversion", ["conversion"]),
        ("Endgame", ["endgame"]),
        ("Positional", ["positional"]),
        ("Openings", ["opening"]),
        ("Time", ["time_management"]),
        ("Mindset", ["consistency", "mental", "adaptability", "endurance"]),
    ]
    radar = []
    for label, ids in radar_groups:
        radar.append({"axis": label, "score": round(mean([sk_by_id[i]["score"] for i in ids]), 1), "skills": ids})

    training_plan = _build_training_plan(skills, core, overview)
    overview["top_priorities"] = [
        {"rank": p["rank"], "skill_id": p["skill_id"], "skill": p["skill"], "title": p["title"], "why": p["why"], "target": p["target"]}
        for p in training_plan["priorities"][:3]
    ]

    return {
        "skills": skills, "radar": radar, "playstyle": playstyle, "overview": overview,
        "training_plan": training_plan,
    }
