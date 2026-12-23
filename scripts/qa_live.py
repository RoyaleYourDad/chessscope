"""Smoke/timing check for live per-move analysis (chessprof.live).

Usage (from repo root):
    python scripts/qa_live.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chessprof import clone, config, live  # noqa: E402

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
# White to move; Qd1-h5?? hangs the queen to ...Nf6xh5.
BLUNDER_FEN = "rnbqkb1r/pppppppp/5n2/8/8/8/PPPP1PPP/RNBQKBNR w KQkq - 0 1"


def main() -> int:
    exe = config.find_engine()
    if exe is None:
        print("Stockfish not found under engine/ — skipping QA.")
        return 1
    print(f"Engine: {exe.name}")
    try:
        for label, fen, uci in (
            ("opening e2e4", START_FEN, "e2e4"),
            ("hanging queen d1h5", BLUNDER_FEN, "d1h5"),
        ):
            t0 = time.perf_counter()
            res = live.analyze_move(fen, uci, depth=12)
            elapsed = time.perf_counter() - t0
            mv = res["move"]
            print(
                f"{label}: {elapsed:.2f}s depth={res['depth']} "
                f"eval={res['eval']['text']} win_white={res['eval']['win_white']:.1f} "
                f"label={mv['label']} severity={mv['severity']} acc={mv['acc']} "
                f"best={mv['best_san']}({mv['best_uci']}) delta={mv['delta_win']} "
                f"status={res['status_after']} themes={mv['themes']}"
            )
            json.dumps(res, allow_nan=False)
        return 0
    finally:
        with clone._ENGINE_LOCK:
            clone._quit_engine()


if __name__ == "__main__":
    raise SystemExit(main())
