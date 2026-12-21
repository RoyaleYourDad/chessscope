"""Calibrate the behavioral clone against the player's own held-out positions."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from chessprof import clone, config  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--samples", type=int, default=60)
    args = ap.parse_args()
    rep = clone.calibrate(args.user, samples=args.samples)
    print(f"\nClone calibration — {args.user} · {rep['samples']} held-out positions")
    print(f"{'metric':<28}{'profile':>10}{'clone':>10}{'delta':>10}{'tol':>8}  ok")
    for r in rep["rows"]:
        t = "—" if r["target"] is None else f"{r['target']:.2f}"
        d = "—" if r["delta"] is None else f"{r['delta']:+.2f}"
        print(f"{r['label']:<28}{t:>10}{r['live']:>10.2f}{d:>10}{r['tol']:>8.1f}  {'PASS' if r['ok'] else 'FAIL'}")
    print(f"\nRepertoire hit rate: {rep['book_hit_pct']:.1f}%")
    print(f"Checks passed: {rep['passed']}/{rep['total']}  →  {'PASS' if rep['pass'] else 'FAIL'}")
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out = config.REPORTS_DIR / f"{args.user.lower()}_clone_calibration.json"
    out.write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(f"Written: {out}\n")
    return 0 if rep["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
PY