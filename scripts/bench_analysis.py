"""Smoke/benchmark helper: analyze the first N games with a preset."""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chessprof import analysis, config, fetch  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--preset", default="quick")
    ap.add_argument("--count", type=int, default=2)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--game", default=None, help="analyze this game id only")
    args = ap.parse_args()

    t0 = time.time()
    idx = fetch.load_index(args.user)
    games = fetch.load_games_with_moves(args.user)
    if args.game:
        games = [g for g in games if g["id"] == args.game]
    else:
        # mix: longest and a bullet game
        games = sorted(games, key=lambda g: g["end_time"])[: args.count]
    print("preset", args.preset, config.PRESETS[args.preset])

    def prog(stage, msg, **kw):
        if kw.get("done") is not None:
            print(f"[{stage}] {msg[:100]} | done {kw.get('done')}/{kw.get('total')} eta {kw.get('eta_seconds')}")

    res = analysis.run_analysis(args.user, games, args.preset, workers=args.workers, refresh=args.refresh, progress=prog)
    print("RESULT", {k: v for k, v in res.items() if k != "failed"}, "total sec", round(time.time() - t0, 1))
    for f in res["failed"]:
        print("FAIL", f["id"], f["error"])
        print(f.get("trace", "")[:1500])
    for g in games[: args.count]:
        a = analysis.load_analysis(args.user, g["id"])
        if not a:
            continue
        s = a["summary"]
        print("GAME", g["id"][:8], g["time_class"], g["user_result"], g["ply_count"], "ms", a["time_ms"],
              "user acc", s["user"]["accuracy"], "opp acc", s["opp"]["accuracy"],
              "labels", s["user"]["labels"], "deep", s["deep_positions"], "/", s["total_positions"])


if __name__ == "__main__":
    main()
