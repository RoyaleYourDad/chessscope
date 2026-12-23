"""Markdown report generator for a computed ChessScope profile."""
from __future__ import annotations

from datetime import datetime, timezone


def _tbl(headers: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(str(h) for h in headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join("" if c is None else str(c).replace("|", "/").replace("\n", " ") for c in r) + " |")
    return "\n".join(out)


def _pct(x, n=0) -> str:
    return "-" if x is None else f"{x:.{n}f}%"


def _num(x, n=1) -> str:
    return "-" if x is None else f"{x:.{n}f}"


def _signed(x, n=1) -> str:
    return "-" if x is None else f"{x:+.{n}f}"


def _fmt_date(ts) -> str:
    if not ts:
        return "-"
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _md_link(text: str, url: str | None) -> str:
    if not url:
        return text
    return f"[{text}]({url})"


def _history_sentence(m: dict) -> str:
    """Truthful description of the local cache when only part of the history was fetched."""
    hist = m.get("history_meta") or {}
    total = m["games_total_history"]
    partial = bool(hist.get("partial"))
    archives = m.get("archives_total") or hist.get("archives")
    cached_months = m.get("cached_months") or hist.get("cached_months")
    if partial:
        where = "local cache"
        if cached_months and archives:
            where = f"local cache ({cached_months} of {archives} monthly archives)"
        elif archives:
            where = f"local cache ({archives} monthly archives)"
        return (
            f"games come from the public Chess.com API; this profile uses a partial history in the {where}: "
            f"{total} standard games cached, {m['games_selected']} match the selected filters, "
            f"{m['games_analyzed']} have cached analysis"
        )
    return (
        f"all games were loaded from the public Chess.com API ({total} standard games in the local history; "
        f"{m['games_selected']} match the selected filters; {m['games_analyzed']} had cached analysis)."
    ).rstrip(".")


def generate_report(profile: dict) -> str:
    m = profile["meta"]
    o = profile["overview"]
    q = profile["quality"]
    t = profile["tactics"]
    op = profile["openings"]
    eg = profile["endgames"]
    cv = profile["conversion"]
    tm = profile["time"]
    ps = profile["psychology"]
    ft = profile["features"]
    res = profile["results"]
    tr = profile["trends"]
    ps_ = profile["playstyle"]
    tp = profile["training_plan"]
    L: list[str] = []
    A = L.append

    A(f"# ChessScope Deep Profile - {m['username']}")
    A("")
    history_note = f"history: {m['games_total_history']}"
    if not m.get("history_complete", True):
        history_note = f"history: {m['games_total_history']} cached"
        if m.get("cached_months") and m.get("archives_total"):
            history_note += f" ({m['cached_months']}/{m['archives_total']} months)"
    A(
        f"**Scope:** {o['filter_label']} &nbsp;|&nbsp; **Games:** {m['games_analyzed']} analyzed of {m['games_selected']} selected "
        f"({history_note}) &nbsp;|&nbsp; **Period:** {m['date_from'] or '-'} to {m['date_to'] or '-'} "
        f"&nbsp;|&nbsp; **User moves analyzed:** {m['user_moves_analyzed']} &nbsp;|&nbsp; **Engine:** {m['engine']} "
        f"(preset {', '.join(m['presets']) or '-'}; base d{', d'.join(map(str, m['base_depths'])) or '-'} -> critical d{', d'.join(map(str, m['critical_depths'])) or '-'}) "
        f"&nbsp;|&nbsp; **Generated:** {_fmt_date(m['generated_at'])}"
    )
    A("")
    if m["analysis_coverage"] < 1.0:
        A(f"> Analysis coverage is {100 * m['analysis_coverage']:.1f}% of selected games. Run the analysis again to fill the remaining games with the same preset.")
        A("")

    # ---------------- Executive summary ------------------------------------
    A("## 1. Executive Summary")
    A("")
    A(f"**{o['archetype']}** &middot; ChessScope Index **{o['skill_index']:.1f}/100** (grade **{o['grade']} - {o['grade_label']}**)")
    A("")
    for para in o["summary_paragraphs"]:
        A(para)
        A("")
    kpi_rows = [
        ["Games / Score", f"{o['games']} ({o['wins']}W {o['draws']}D {o['losses']}L), {_pct(o['score_pct'], 1)}"],
        ["Move accuracy (user / opponents)", f"{_pct(o['accuracy'], 1)} / {_pct(o['accuracy_opp'], 1)}"],
        ["Average centipawn loss (user / opp.)", f"{_num(o['acpl'], 1)} / {_num(o['acpl_opp'], 1)}"],
        ["Rating performance", f"{_num(o['performance_rating'], 0)} (avg opp {_num(o['avg_opp_rating'], 0)}; expected {_pct(o['expected_score_pct'], 1)}, actual {_pct(o['actual_score_pct'], 1)}, delta {_signed(o['luck_delta'], 1)})"],
        ["Rating change (primary: " + str(o["primary_time_class"]) + ")", f"{o['ratings'].get('start')} -> {o['ratings'].get('end')} (peak {o['ratings'].get('peak')}, low {o['ratings'].get('low')})"],
        ["Blunders / mistakes+misses / inaccuracies per 100", f"{_num(q['rates']['blunder'], 1)} / {_num(q['rates']['mistake'] + q['rates']['miss'], 1)} / {_num(q['rates']['inaccuracy'], 1)} (weighted {_num(q['rates']['weighted'], 1)})"],
        ["Winning positions converted", f"{cv['converted']}/{cv['reached_winning']} ({_pct((cv['conversion_rate'] or 0) * 100 if cv['reached_winning'] else None, 0)})"],
        ["Comebacks from losing positions", f"{cv['comebacks']} wins, {cv['draws_from_losing']} draws from {cv['reached_losing']} losing positions"],
    ]
    A(_tbl(["Metric", "Value"], kpi_rows))
    A("")
    if profile.get("comparison"):
        c = profile["comparison"]
        d = c["deltas"]
        A(f"**Previous-period comparison** ({c['previous_period']['from']} to {c['previous_period']['to']} vs {c['current_period']['from']} to {c['current_period']['to']}): "
          f"accuracy {_signed(d.get('accuracy'), 1)} pts, score {_signed(d.get('score_pct'), 1)} pts, weighted errors {_signed(d.get('weighted_per_100'), 1)} per 100, "
          f"blunders {_signed(d.get('blunder_per_100'), 1)} per 100, conversion {_signed(d.get('conversion_rate'), 1)} pts.")
        A("")

    # ---------------- Skill scorecard ---------------------------------------
    A("## 2. Skill Scorecard")
    A("")
    A("Scores are rubric-based (0-100) and derived only from the moves in this sample. **Confidence** reflects sample size (moves, games, positions relevant to that skill).")
    A("")
    A(_tbl(
        ["Skill", "Category", "Score", "Grade", "Confidence", "Weight", "Verdict"],
        [[s["name"], s["category"], f"{s['score']:.0f}", f"{s['grade']} ({s['grade_label']})", f"{s['confidence']:.2f}", f"{s['weight']:.2f}", s["summary"][:190] + ("..." if len(s["summary"]) > 190 else "")]
         for s in profile["skills"]],
    ))
    A("")
    A("### Strengths")
    A("")
    for s in o["strengths"]:
        A(f"- **{s['name']} - {s['score']:.0f}/100 ({s['grade']}):** {s['summary']}")
    A("")
    A("### Weaknesses & Leaks")
    A("")
    for s in o["weaknesses"]:
        A(f"- **{s['name']} - {s['score']:.0f}/100 ({s['grade']}):** {s['summary']}")
        if s.get("evidence"):
            for e in s["evidence"][:2]:
                A(f"  - Evidence: {e['text']} - {e['note']} ({_md_link('game', e['url'])})")
    A("")

    # ---------------- Skill deep dive ---------------------------------------
    A("## 3. Skill-by-Skill Deep Dive")
    A("")
    for s in profile["skills"]:
        A(f"### {s['name']} - {s['score']:.0f}/100 ({s['grade']}, confidence {s['confidence']:.2f})")
        A("")
        A(s["summary"])
        A("")
        st = s.get("stats") or {}
        simple = []
        for k, v in st.items():
            if isinstance(v, (int, float, str)) or v is None:
                simple.append([k.replace("_", " "), v])
            elif isinstance(v, dict) and k in ("after_win", "after_loss", "after_draw", "baseline", "vs_higher_rated", "vs_lower_rated"):
                simple.append([k.replace("_", " "), ", ".join(f"{kk}={vv}" for kk, vv in v.items() if not isinstance(vv, (dict, list)))])
        if simple:
            A(_tbl(["Metric", "Value"], simple[:14]))
            A("")
        if s.get("evidence"):
            A("**Evidence from your games:**")
            for e in s["evidence"]:
                A(f"- {e['text']}: {e['note'] or e['label']} - {_md_link('view game', e['url'])}")
            A("")
        A("**What to do:**")
        for a in s["advice"]:
            A(f"- {a}")
        A("")
        A("**Drills:**")
        for dr in s["drills"]:
            A(f"- {dr}")
        A("")

    # ---------------- Playstyle --------------------------------------------
    A("## 4. Playstyle & Archetype")
    A("")
    A(f"**Archetype: {ps_['archetype']}**")
    A("")
    A(ps_["archetype_desc"])
    A("")
    A(_tbl(["Dimension", "Score (0-100)", "What it measures", "Reads"],
           [[d["name"], f"{d['score']:.0f}", d["desc"], "; ".join(d["reads"])] for d in ps_["dimensions"]]))
    A("")

    # ---------------- Openings ---------------------------------------------
    A("## 5. Openings & Repertoire")
    A("")
    b = op["breadth"]
    A(f"Repertoire breadth: **{b['unique_families']} opening families** ({b['unique_variations']} top variations, {b['unique_eco']} ECO codes). "
      f"Most frequent family: **{b['top_family']}** ({b['top_family_share']:.0f}% of analyzed games). "
      f"Normalised opening entropy: {b['entropy_normalized']:.2f} (higher = more varied, lower = more predictable).")
    A("")
    if op["families"]:
        A(_tbl(
            ["Opening family", "Colour", "Games", "W-D-L", "Score", "Shrunk score", "Opening acc.", "Eval after opening", "Verdict"],
            [[f["family"], f["color"], f["games"], f"{f['wins']}-{f['draws']}-{f['losses']}", _pct(f["score_pct"], 1), _pct(f["score_shrunk"], 1),
              _pct(f["opening_accuracy"], 1), ("-" if f["open_eval_user_pawns"] is None else f"{f['open_eval_user_pawns']:+.2f}"),
              f"{f['verdict']}" + (f" - {f['reason']}" if f["reason"] else "")] for f in op["families"]]
        ))
        A("")
        A("_Shrunk score pulls small samples toward 50% (prior: 2 points in 4 games) so a 1-0 opening does not look like a strength._")
        A("")
    if op["leaks"]:
        A("### Opening Leaks")
        A("")
        for x in op["leaks"][:8]:
            ex = x["examples"][0] if x["examples"] else None
            link = f" - {_md_link('example game', ex['url'])}" if ex else ""
            ev_txt = "-" if x["open_eval_user_pawns"] is None else f"{x['open_eval_user_pawns']:+.2f}"
            A(
                f"- **{x['family']} as {x['color']}** ({x['games']} games, score {_pct(x['score_pct'], 0)}, "
                f"opening accuracy {_pct(x['opening_accuracy'], 0)}, avg eval {ev_txt}). {x['reason']}{link}"
            )
        A("")
    if op["strengths"]:
        A("### Opening Strengths")
        A("")
        for x in op["strengths"][:8]:
            A(f"- **{x['family']} as {x['color']}** ({x['games']} games, score {_pct(x['score_pct'], 0)}, opening accuracy {_pct(x['opening_accuracy'], 0)}): {x['reason']}")
        A("")
    if op["white_first_moves"]:
        A("### First moves as White / replies as Black")
        A("")
        A("**White first moves**")
        A(_tbl(["Move", "Games", "W-D-L", "Score", "Accuracy", "Eval after opening"],
               [[x["move"], x["games"], f"{x['wins']}-{x['draws']}-{x['losses']}", _pct(x["score_pct"], 1), _pct(x["accuracy"], 1),
                 "-" if x["eval_after_opening"] is None else f"{x['eval_after_opening']:+.2f}"] for x in op["white_first_moves"]]))
        A("")
        if op["black_responses"]:
            A("**Black first replies**")
            A(_tbl(["Reply", "Games", "W-D-L", "Score", "Accuracy", "Eval after opening"],
                   [[x["move"], x["games"], f"{x['wins']}-{x['draws']}-{x['losses']}", _pct(x["score_pct"], 1), _pct(x["accuracy"], 1),
                     "-" if x["eval_after_opening"] is None else f"{x['eval_after_opening']:+.2f}"] for x in op["black_responses"]]))
            A("")

    # ---------------- Tactics & errors --------------------------------------
    A("## 6. Tactics, Errors & Recurring Themes")
    A("")
    A("### Move quality distribution")
    A("")
    A(_tbl(["Label", "Your moves", "% of your moves", "Opponent moves", "% of opponent moves"],
           [[k.title(), q["labels"].get(k, 0), _pct(100 * q["labels"].get(k, 0) / max(1, q["moves"]), 2),
             q["opp_labels"].get(k, 0), _pct(100 * q["opp_labels"].get(k, 0) / max(1, q["opp_moves"]), 2)]
            for k in ("brilliant", "great", "best", "excellent", "good", "tricky", "inaccuracy", "mistake", "miss", "blunder")]))
    A("")
    A("### Accuracy & errors by phase")
    A("")
    A(_tbl(["Phase", "Moves", "Share", "Accuracy", "ACPL", "Blunders", "Mistakes+Misses", "Inaccuracies", "Weighted errors/100"],
           [[ph, g["moves"], f"{g['share']:.1f}%", _pct(g["accuracy"], 1), _num(g["acpl"], 1),
             g["labels"].get("blunder", 0), g["labels"].get("mistake", 0) + g["labels"].get("miss", 0), g["labels"].get("inaccuracy", 0), _num(g["weighted_per_100"], 1)]
            for ph, g in q["by_phase"].items()]))
    A("")
    A("### Accuracy by position state (win probability before the move)")
    A("")
    A(_tbl(["State", "Win% band", "Moves", "Accuracy", "ACPL", "Weighted errors/100"],
           [[name, {"winning": "80-100%", "better": "60-80%", "balanced": "40-60%", "worse": "20-40%", "losing": "0-20%"}[name],
             g["moves"], _pct(g["accuracy"], 1), _num(g["acpl"], 1), _num(g["weighted_per_100"], 1)] for name, g in q["by_state"].items()]))
    A("")
    A("### Accuracy by move number")
    A("")
    A(_tbl(["Moves", "Moves played", "Accuracy", "ACPL", "Weighted errors/100", "Blunders"],
           [[x["bucket"], x["moves"], _pct(x["accuracy"], 1), _num(x["acpl"], 1), _num(x["weighted_per_100"], 1), x["labels"].get("blunder", 0)] for x in q["by_move_bucket"]]))
    A("")
    A("### Recurring error themes")
    A("")
    if t["themes"]:
        A(_tbl(["Theme", "Count", "Per 100 moves", "Avg win% lost", "Example"],
               [[th["theme"], th["count"], _num(th["per_100"], 2), _num(th["avg_loss_win"], 1),
                 (th["examples"][0]["text"] + " - " + th["examples"][0]["note"]) if th["examples"] else ""] for th in t["themes"]]))
        A("")
        A(f"Tactical errors account for **{t['tactical_error_share']:.0f}%** of your errors; quiet/positional errors **{t['quiet_error_share']:.0f}%**. "
          f"Opponents made {t['opp_errors_faced']} clear errors (blunders/mistakes/misses); you punished {t['opp_errors_exploited']} "
          f"({100 * (t['opp_punish_rate'] or 0):.0f}%).")
        A("")
    else:
        A("No recurring error themes were classified for this sample yet.")
        A("")
    A("### Blunder gallery (largest errors)")
    A("")
    if t["blunder_gallery"]:
        A(_tbl(["#", "Move", "Played / Best", "Theme(s)", "Phase", "Win% before -> after", "Opponent", "Game"],
               [[i + 1, f"{x['move_num']}. {x['san']} ({'White' if x['user_color'] == 'white' else 'Black'})", f"{x['san']} / {x['best_san']}",
                 ", ".join(x["themes"]) or "-", x["phase"], f"{x['win_before']:.0f}% -> {x['win_after']:.0f}%",
                 f"{x['opp_username']} ({x['opp_rating']})", _md_link(f"{x['time_class']} {x['date'][:10] if x['date'] else ''}", x["url"])]
                for i, x in enumerate(t["blunder_gallery"][:10])]))
        A("")
    if t["great_moves"]:
        A("### Brilliant & great finds")
        A("")
        A(_tbl(["Move", "Type", "Motifs", "Phase", "Win% before -> after", "Opponent", "Game"],
               [[f"{x['move_num']}. {x['san']}", x["kind"].title(), ", ".join(x["tags"]) or "-", x["phase"],
                 f"{x['win_before']:.0f}% -> {x['win_after']:.0f}%", f"{x['opp_username']} ({x['opp_rating']})", _md_link("game", x["url"])]
                for x in t["great_moves"][:10]]))
        A("")

    # ---------------- Conversion & endgames --------------------------------
    A("## 7. Conversion, Composure & Endgames")
    A("")
    A(f"- Winning positions reached (>=80% win probability at some point): **{cv['reached_winning']}**; converted: **{cv['converted']}** ({_pct((cv['conversion_rate'] or 0) * 100 if cv['reached_winning'] else None, 0)}).")
    A(f"- Blown wins: **{cv['blown_wins']}** (severe, from >=90%: **{cv['severe_blown_wins']}**). Points dropped from winning positions: **{cv['points_dropped_from_winning']}**.")
    A(f"- Losing positions reached (<=20%): **{cv['reached_losing']}**; saved: **{cv['saved']}** ({cv['comebacks']} wins, {cv['draws_from_losing']} draws). Points gained from losing positions: **{cv['points_gained_from_losing']}**.")
    A(f"- Missed wins: **{t['missed_wins_count']}**; missed forced mates: **{t['missed_mates_count']}**.")
    A(f"- Close games (average distance from 50% win probability <= 8 points): {cv['close_games']['games']} games, score {_pct(cv['close_games']['score_pct'], 1)}, accuracy {_pct(cv['close_games']['accuracy'], 1)}.")
    A("")
    if cv["blown_win_examples"]:
        A("**Blown wins**")
        A(_tbl(["Opponent", "Result", "Peak win%", "Opening", "Format", "Date", "Game"],
               [[f"{x['opp_username']} ({x['opp_rating']})", x["user_result"], _pct(x["max_wp"], 0), x["opening_family"], x["time_class"], (x["date"] or "")[:10], _md_link("game", x["url"])]
                for x in cv["blown_win_examples"][:8]]))
        A("")
    if cv["comeback_examples"]:
        A("**Comebacks**")
        A(_tbl(["Opponent", "Result", "Lowest win%", "Peak win%", "Opening", "Format", "Game"],
               [[f"{x['opp_username']} ({x['opp_rating']})", x["user_result"], _pct(x["min_wp"], 0), _pct(x["max_wp"], 0), x["opening_family"], x["time_class"], _md_link("game", x["url"])]
                for x in cv["comeback_examples"][:6]]))
        A("")
    ego = eg["overall"]
    A("### Endgames")
    A("")
    A(f"You played **{ego['moves']} endgame moves** ({ego['share']:.1f}% of your moves) at **{_pct(ego['accuracy'], 1)}** accuracy ({_num(ego['weighted_per_100'], 1)} weighted errors per 100, ACPL {_num(ego['acpl'], 1)}). "
      f"{eg['games']['games']} analyzed games reached an endgame, where you scored {_pct(eg['games']['score_pct'], 1)}. "
      f"In {eg['long_games']['games']} long games (60+ plies) you scored {_pct(eg['long_games']['score_pct'], 1)} at {_pct(eg['long_games']['accuracy'], 1)} accuracy.")
    A("")
    if eg["types"]:
        A(_tbl(["Endgame type", "Moves", "Share", "Accuracy", "ACPL", "Weighted errors/100"],
               [[x["type"], x["moves"], f"{x['share']:.1f}%", _pct(x["accuracy"], 1), _num(x["acpl"], 1), _num(x["weighted_per_100"], 1)] for x in eg["types"]]))
        A("")

    # ---------------- Time & psychology ------------------------------------
    A("## 8. Time Management & Clock")
    A("")
    if tm.get("available"):
        th = tm["think"]
        A(f"- Average time per move: **{_num(th['avg_spent'], 2)}s** (median {_num(th['median_spent'], 2)}s); on good moves {_num(th['avg_on_good_moves'], 2)}s vs on errors {_num(th['avg_on_errors'], 2)}s.")
        A(f"- Instant moves (<0.5s): {tm['instant']['moves']} ({tm['instant_share']:.1f}%) at {_pct(tm['instant']['accuracy'], 1)} accuracy; fast moves (<1.5s): {tm['fast_share']:.1f}%.")
        tpre = tm["time_pressure"]
        A(f"- Time trouble (<= max(8s, 8% of base clock)): {tpre['trouble']['moves']} moves ({tpre['trouble_share']:.1f}%) at {_pct(tpre['trouble']['accuracy'], 1)} accuracy vs {_pct(tpre['normal']['accuracy'], 1)} normally "
          f"({_signed(tpre.get('accuracy_delta'), 1)} points; weighted errors {_num(tpre['trouble']['weighted_per_100'], 1)} vs {_num(tpre['normal']['weighted_per_100'], 1)} per 100).")
        A(f"- Results on the clock: **{tm['timeout']['losses_on_time']} losses on time** ({tm['timeout']['loss_share']:.0f}% of losses; {tm['timeout']['per_100_games']:.1f} per 100 games) and {tm['timeout']['wins_on_time']} wins on time ({tm['timeout']['wins_on_time_share']:.0f}% of wins).")
        A(f"- Flag-risk games (clock dropped <=10% of base): {tm['pace']['flag_risk_games']} ({tm['pace']['flag_risk_share']:.1f}%); average game length {_num(tm['pace']['avg_game_minutes'], 1)} minutes.")
        A("")
        A("**Accuracy by time spent on the move**")
        A(_tbl(["Time spent", "Moves", "Share", "Accuracy", "Blunders", "Weighted errors/100"],
               [[x["bucket"], x["moves"], f"{x['share']:.1f}%", _pct(x["accuracy"], 1), (x.get("labels") or {}).get("blunder", 0), _num(x["weighted_per_100"], 1)] for x in tm["by_time_spent"]]))
        A("")
        A("**Accuracy by remaining clock fraction**")
        A(_tbl(["Clock remaining", "Moves", "Accuracy", "Blunders", "Weighted errors/100"],
               [[x["bucket"], x["moves"], _pct(x["accuracy"], 1), (x.get("labels") or {}).get("blunder", 0), _num(x["weighted_per_100"], 1)] for x in tm["by_clock"]]))
        A("")
    else:
        A("No clock annotations were available for this sample.")
        A("")

    A("## 9. Psychology, Tilt, Sessions & Timing")
    A("")
    tilt = ps["tilt"]
    A("### Momentum & tilt")
    A("")
    A(_tbl(["Previous game", "Next games", "Score", "Accuracy", "Weighted errors/100"],
           [[label, d["games"], _pct(d["score_pct"], 1), _pct(d["accuracy"], 1), _num(d["w_err"], 1)]
            for label, d in (("After a win", tilt["after_win"]), ("After a loss", tilt["after_loss"]), ("After a draw", tilt["after_draw"]), ("Baseline", tilt["baseline"]))]))
    A("")
    if tilt.get("accuracy_gap_loss_minus_win") is not None:
        A(f"Accuracy after a loss minus accuracy after a win: **{_signed(tilt['accuracy_gap_loss_minus_win'], 1)} points** (negative = tilt). "
          f"Score gap: {_signed(tilt.get('score_gap_loss_minus_win'), 1)} points. After a sloppy game (top-quartile error rate), the next game averages {_pct(tilt['after_sloppy_game']['accuracy'], 1)} accuracy over {tilt['after_sloppy_game']['games']} games.")
        A("")
    A("### Streaks, sessions & time of day")
    A("")
    st = ps["streaks"]
    A(f"- Longest win streak: {st['max_win_streak']}; longest losing streak: {st['max_loss_streak']}; current: {st['current']['length']} {st['current']['type']}(s).")
    A(f"- Sessions (games within 45 min of each other): {ps['sessions']['count']} sessions, average {_num(ps['sessions']['avg_games'], 1)} games, longest {ps['sessions']['longest']} games. "
      f"Fatigue delta (games 4+ vs 1st game): {_signed(ps['sessions'].get('fatigue_delta'), 1)} accuracy points.")
    A("")
    if ps["sessions"]["by_index"]:
        A(_tbl(["Game within session", "Games", "Score", "Accuracy", "Weighted errors/100"],
               [[x["bucket"], x["games"], _pct(x["score_pct"], 1), _pct(x["accuracy"], 1), _num(x["w_err"], 1)] for x in ps["sessions"]["by_index"]]))
        A("")
    A("**Performance by UTC time-of-day block**")
    A(_tbl(["UTC hours", "Games", "Score", "Accuracy"],
           [[x["bucket"], x["games"], _pct(x["score_pct"], 1), _pct(x["accuracy"], 1)] for x in ps["by_hour"]]))
    A("")
    A("**Performance by UTC weekday**")
    A(_tbl(["Day", "Games", "Score", "Accuracy"],
           [[x["day"], x["games"], _pct(x["score_pct"], 1), _pct(x["accuracy"], 1)] for x in ps["by_weekday"]]))
    A("")

    # ---------------- Results & ratings ------------------------------------
    A("## 10. Results, Ratings & Matchups")
    A("")
    A("### By time class")
    A("")
    A(_tbl(["Time class", "Games", "W-D-L", "Score", "Accuracy", "Expected (Elo)", "Performance", "Avg opp", "Rating start -> end (peak)"],
           [[tc, d["games"], f"{d['wins']}-{d['draws']}-{d['losses']}", _pct(d["score_pct"], 1), _pct(d["accuracy"], 1), _pct(d.get("expected_score_pct"), 1),
             _num(d.get("performance_rating"), 0), _num(d.get("avg_opp_rating"), 0), f"{d.get('start')} -> {d.get('end')} ({d.get('peak')})"]
            for tc, d in sorted(res["by_time_class"].items(), key=lambda kv: -kv[1]["games"])]))
    A("")
    A("### By colour")
    A("")
    A(_tbl(["Colour", "Games", "W-D-L", "Score", "Accuracy", "Rating change"],
           [[col, d["games"], f"{d['wins']}-{d['draws']}-{d['losses']}", _pct(d["score_pct"], 1), _pct(d["accuracy"], 1), _signed(d.get("change"), 0)] for col, d in res["by_color"].items()]))
    A("")
    A("### By opponent strength")
    A("")
    A(_tbl(["Matchup (your rating - opponent rating)", "Games", "W-D-L", "Score", "Expected (Elo)", "Accuracy"],
           [[d["bucket"], d["games"], f"{d['wins']}-{d['draws']}-{d['losses']}", _pct(d["score_pct"], 1), _pct(d.get("expected_score_pct"), 1), _pct(d["accuracy"], 1)] for d in res["by_rating_diff"]]))
    A("")
    if res["upsets"]:
        A("**Biggest upsets (wins vs opponents rated 100+ above you):** " + ", ".join(f"{x['opp_username']} ({x['opp_rating']}) {_md_link('game', x['url'])}" for x in res["upsets"][:5]))
        A("")
    if res["bad_losses"]:
        A("**Most costly losses (vs opponents rated 100+ below you):** " + ", ".join(f"{x['opp_username']} ({x['opp_rating']}) {_md_link('game', x['url'])}" for x in res["bad_losses"][:5]))
        A("")
    term = res["terminations"]
    A("### How games ended")
    A("")
    A(_tbl(["Outcome", "Breakdown"],
           [["Won by", ", ".join(f"{k}: {v}" for k, v in sorted(term["won_by"].items(), key=lambda kv: -kv[1])) or "-"],
            ["Lost by", ", ".join(f"{k}: {v}" for k, v in sorted(term["lost_by"].items(), key=lambda kv: -kv[1])) or "-"],
            ["Drawn by", ", ".join(f"{k}: {v}" for k, v in sorted(term["drawn_by"].items(), key=lambda kv: -kv[1])) or "-"]]))
    A("")

    # ---------------- Trends ------------------------------------------------
    A("## 11. Trends Over Time")
    A("")
    if tr["monthly"]:
        A(_tbl(["Month", "Games", "W-D-L", "Score", "Accuracy", "Weighted errors/100", "Blunders/100"],
               [[x["month"], x["games"], f"{x['wins']}-{x['draws']}-{x['losses']}", _pct(x["score_pct"], 1), _pct(x["accuracy"], 1), _num(x["w_err"], 1), _num(x["blunder_per_100"], 2)] for x in tr["monthly"]]))
        A("")

    # ---------------- Training plan -----------------------------------------
    A("## 12. Personalised Training Plan")
    A("")
    A(f"### {tp['headline']}")
    A("")
    for p in tp["priorities"]:
        A(f"#### {p['title']} (confidence {p['confidence']:.2f})")
        A("")
        A(f"**Why it matters:** {p['why']}")
        A("")
        A(f"**Target:** {p['target']}")
        A("")
        A("**Drills:**")
        for dr in p["drills"]:
            A(f"- {dr}")
        A("")
    A("### Weekly plan")
    A("")
    A(_tbl(["Day", "Focus", "Minutes", "Tasks"],
           [[w["day"], w["focus"], w["minutes"], "<br>".join(f"- {task}" for task in w["tasks"])] for w in tp["weekly_plan"]]))
    A("")
    A("### Milestones")
    A("")
    for ms in tp["milestones"]:
        A(f"- {ms}")
    A("")
    A("### Principles to repeat every game")
    A("")
    for pr in tp["principles"]:
        A(f"- {pr}")
    A("")

    # ---------------- Puzzle deck preview -----------------------------------
    A("## 13. Your Blunders as Puzzles (preview)")
    A("")
    A(f"The app's **Puzzles** tab contains {len(t['practice'])} interactive positions taken from your own mistakes. Preview:")
    A("")
    for i, pz in enumerate(t["practice"][:12], start=1):
        A(f"{i}. Move {pz['move_num']} vs {pz['opp_username']} ({pz['time_class']}, {pz['date'][:10] if pz['date'] else ''}): **{pz['best_san']}** was best instead of {pz['played_san']} ({', '.join(pz['themes']) or pz['label']}). FEN: `{pz['fen']}` - {_md_link('game', pz['url'])}")
    A("")

    # ---------------- Methodology -------------------------------------------
    A("## 14. Methodology, Data & Limitations")
    A("")
    A(f"- **Data:** {_history_sentence(m)} Non-standard variants (Chess960, etc.) are excluded.")
    A(f"- **Engine:** {m['engine']} runs locally (no games leave the machine). Every position is evaluated in pass 1 (MultiPV 2). Pass 2 automatically re-evaluates suspicious, decisive, sharp or material-conceding positions at a higher depth with 3 lines ({m['deep_positions']} of {m['total_positions']} positions were deep-checked in this sample).")
    A("- **Accuracy:** each move's accuracy is derived from the drop in rating-aware expected points (winning chances) (Lichess-style formula: `103.1668 * exp(-0.04354 * drop) - 3.1669`), with mate scores treated as 100%/0%. ACPL is the average capped centipawn loss.")
    A("- **Labels:** Best/Excellent/Good/Inaccuracy/Mistake/Blunder come from expected-points-loss thresholds (0 / 2 / 5 / 10 / 20 EP points, Chess.com-style rating-aware model) with Best when the engine's top move was played. Brilliant = a good piece sacrifice that is the best or nearly-best move, played from a non-winning position and leaving a playable position (more generous for lower-rated players). Great = a move critical to the outcome: the only good move, with a large expected-points gap to the second-best line. Tricky = a Good/Inaccuracy move creating a sacrifice or tactical threat the best move does not create (no retreats or simple recaptures). Miss = failing to capitalize on the opponent's mistake or missing a forced mate.")
    A("- **Themes:** tactical motifs (fork, pin, skewer, discovered attack, double check, back-rank/smothered mate, hanging/loose piece, removing the defender, promotion, sacrifice) are detected on the board for your move, the engine's best alternative and the opponent's refutation.")
    A("- **Skill scores** are a transparent rubric mapped from measured error rates, accuracy in specific game states, conversion rates, opening/endgame/time statistics and consistency metrics. They are **not** an official rating and they are only as reliable as the sample size behind them; the confidence column tells you how much evidence backs each score.")
    A("- **Clock data:** taken from PGN clock annotations. Bullet clocks have 0.1s resolution and increments can make very short think times noisy. Times of day are UTC.")
    A("- **Small samples:** opening families, endgame types, tilt buckets and rating groups need several games before they mean much; the report flags confidence and shrinks small-sample scores toward the average.")
    A("")
    A("---")
    A(f"*Generated by ChessScope {m['version']} - deep local chess profiling. Re-run the analysis with a different time period, colour or time control to compare splits.*")
    A("")
    return "\n".join(L)
