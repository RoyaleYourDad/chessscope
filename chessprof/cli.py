"""Command line interface for ChessScope."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import config, fetch, filters, profile as profile_mod, report as report_mod, server as server_mod
from .analysis import analysis_dir, load_all_analyses, run_analysis


def _add_filter_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--since", default=None, help="Start date (YYYY-MM-DD, ISO or epoch). Inclusive.")
    p.add_argument("--until", default=None, help="End date (YYYY-MM-DD, ISO or epoch). Inclusive.")
    p.add_argument("--last-days", type=int, default=None, help="Only include games from the last N days.")
    p.add_argument("--time-class", action="append", default=None, help="bullet / blitz / rapid / daily (repeatable or comma separated).")
    p.add_argument("--color", choices=["all", "white", "black"], default="all")
    p.add_argument("--rated-only", action="store_true")


def _flt_from_args(args) -> dict:
    since = args.since
    if getattr(args, "last_days", None):
        since = int(time.time() - args.last_days * 86400)
    tcs: list[str] = []
    for tc in (args.time_class or []):
        tcs.extend(x.strip() for x in str(tc).split(",") if x.strip())
    return filters.normalize_filters(since=since, until=args.until, time_classes=tcs, color=args.color, rated_only=args.rated_only)


def _print_profile_summary(prof: dict) -> None:
    o = prof["overview"]
    m = prof["meta"]
    print("")
    print(f"=== {m['username']} - ChessScope profile ({m['filter_label']}) ===")
    print(f"Games: {m['games_analyzed']} analyzed / {m['games_selected']} selected  |  period: {m['date_from']} .. {m['date_to']}  |  moves: {m['user_moves_analyzed']}")
    print(f"Record: {o['wins']}W {o['draws']}D {o['losses']}L ({o['score_pct']}%)  |  accuracy {o['accuracy']}% vs opp {o['accuracy_opp']}%  |  ACPL {o['acpl']}")
    print(f"Index: {o['skill_index']}/100 ({o['grade']} - {o['grade_label']})  |  archetype: {o['archetype']}")
    print("Skills:")
    for s in prof["skills"]:
        bar = "#" * int(round(s["score"] / 5)) + "." * (20 - int(round(s["score"] / 5)))
        print(f"  {s['name']:<28} {s['score']:5.1f} {s['grade']:<2} [{bar}] conf {s['confidence']:.2f}")
    tp = prof["training_plan"]
    print("Top priorities:")
    for p in tp["priorities"][:4]:
        print(f"  {p['rank']}. {p['skill']} ({p['score']:.0f}/100) - {p['target']}")
    if prof.get("comparison"):
        d = prof["comparison"]["deltas"]
        print("Vs previous period: " + ", ".join(f"{k} {v:+}" for k, v in d.items() if isinstance(v, (int, float))))
    print("")


def cmd_fetch(args) -> int:
    def prog(stage, msg, **kw):
        if stage != "fetching" or "Archive" not in msg:
            print(f"[fetch] {msg}")

    res = fetch.fetch_user_games(args.user, progress=prog)
    idx = res["index"]
    print(f"Cached {len(idx['games'])} games for {args.user}.")
    return 0


def cmd_analyze(args) -> int:
    config.ensure_dirs()
    flt = _flt_from_args(args)
    print(f"Fetching games for {args.user} from Chess.com...")
    data = fetch.fetch_user_games(args.user, progress=lambda stage, msg, **kw: print(f"[fetch] {msg}") if ("Archive" not in msg or msg.endswith(")") and msg.split("(")[-1].startswith("1/")) else None)
    idx = data["index"]
    selected = filters.filter_games(idx["games"], flt)
    ids = {g["id"] for g in selected}
    records = [r for r in data["records"] if r["id"] in ids]
    records.sort(key=lambda r: r.get("end_time") or 0)
    if args.max_games:
        records = records[-args.max_games:]
    if not records:
        print("No games matched the filters.")
        return 1
    preset = config.PRESETS[args.preset]
    print(f"Analyzing {len(records)} games with preset '{args.preset}' (base d{preset['base_depth']} -> critical d{preset['critical_depth']})...")
    last = {"t": 0.0}

    def prog(stage, msg, **kw):
        now = time.time()
        if kw.get("finished") or now - last["t"] > 2.0 or kw.get("failed"):
            last["t"] = now
            done, total, failed = kw.get("done"), kw.get("total"), kw.get("failed", 0)
            eta = kw.get("eta_seconds")
            eta_s = f" ETA {int(eta)}s" if isinstance(eta, (int, float)) else ""
            print(f"[analyze] {done}/{total} failed={failed}{eta_s} | {msg[:90]}", flush=True)

    result = run_analysis(args.user, records, args.preset, workers=args.workers, refresh=args.refresh, progress=prog)
    print(f"Analyzed {result['analyzed']} games, skipped {result['skipped']} cached, failed {len(result['failed'])}.")
    for f in result["failed"][:5]:
        print(f"  FAILED {f['id']}: {f['error']}")
    prof = profile_mod.compute_profile(
        args.user, since=flt.get("since"), until=flt.get("until"), time_classes=flt.get("time_classes"),
        color=flt.get("color"), rated_only=flt.get("rated_only"), include_comparison=True,
    )
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    slug = fetch._slug(args.user)
    (config.REPORTS_DIR / f"{slug}_profile.json").write_text(json.dumps(prof, ensure_ascii=False, indent=1), encoding="utf-8")
    (config.REPORTS_DIR / f"{slug}_report.md").write_text(report_mod.generate_report(prof), encoding="utf-8")
    _print_profile_summary(prof)
    print(f"Report written to {config.REPORTS_DIR / (slug + '_report.md')}")
    print(f"Profile JSON written to {config.REPORTS_DIR / (slug + '_profile.json')}")
    return 0


def cmd_profile(args) -> int:
    flt = _flt_from_args(args)
    prof = profile_mod.compute_profile(
        args.user, since=flt.get("since"), until=flt.get("until"), time_classes=flt.get("time_classes"),
        color=flt.get("color"), rated_only=flt.get("rated_only"), include_comparison=not args.no_compare,
    )
    if not prof["meta"]["games_analyzed"]:
        print("No analyzed games in this selection. Run 'analyze' first.")
        return 1
    if args.format == "json":
        text = json.dumps(prof, ensure_ascii=False, indent=1)
    else:
        text = report_mod.generate_report(prof)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"Written to {args.out}")
    else:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
        print(text)
    return 0


def cmd_serve(args) -> int:
    server_mod.serve(host=args.host, port=args.port, open_browser=not args.no_open)
    return 0


def cmd_status(args) -> int:
    idx = fetch.load_index(args.user)
    if not idx:
        print(f"No cached data for {args.user}. Run 'analyze {args.user}' first.")
        return 1
    adir = analysis_dir(args.user)
    analyses = load_all_analyses(args.user)
    presets: dict[str, int] = {}
    for a in analyses.values():
        presets[a.get("preset", "?")] = presets.get(a.get("preset", "?"), 0) + 1
    print(f"User: {idx.get('username')} | games cached: {len(idx.get('games', []))} | analyses: {len(analyses)} | by preset: {presets or '-'}")
    exe = config.find_engine()
    print(f"Engine: {exe or 'not downloaded yet'}")
    return 0


def cmd_doctor(args) -> int:
    config.ensure_dirs()
    exe = config.find_engine()
    print(f"ChessScope {config.VERSION}")
    print(f"Python {sys.version.split()[0]}")
    print(f"Project root: {config.ROOT}")
    print(f"Stockfish: {exe or 'not found (will be downloaded automatically on first analysis)'}")
    print(f"Data dir: {config.DATA_DIR}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="chessprof", description="ChessScope - deep Chess.com game analysis & skill profiling.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("analyze", help="Fetch all games from Chess.com, run deep Stockfish analysis, build profile & report")
    p.add_argument("user")
    p.add_argument("--preset", choices=list(config.PRESETS.keys()), default="deep")
    p.add_argument("--workers", type=int, default=None)
    p.add_argument("--refresh", action="store_true", help="Re-analyze games even if cached")
    p.add_argument("--max-games", type=int, default=None, help="Only analyze the most recent N games matching filters")
    _add_filter_args(p)
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("profile", help="Build a profile/report from cached analyses (with optional period filters)")
    p.add_argument("user")
    p.add_argument("--format", choices=["md", "json"], default="md")
    p.add_argument("--out", default=None)
    p.add_argument("--no-compare", action="store_true")
    _add_filter_args(p)
    p.set_defaults(func=cmd_profile)

    p = sub.add_parser("serve", help="Start the local web app")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--no-open", action="store_true")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("fetch", help="Only fetch/cache games from Chess.com")
    p.add_argument("user")
    p.set_defaults(func=cmd_fetch)

    p = sub.add_parser("status", help="Show cached games/analyses status")
    p.add_argument("user")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("doctor", help="Check environment and engine")
    p.set_defaults(func=cmd_doctor)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
