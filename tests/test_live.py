"""Tests for chessprof.live (live per-move analysis).

Run from the repo root:
    python -m unittest tests.test_live -v
Engine-dependent tests are skipped cleanly when Stockfish is not installed.
"""
from __future__ import annotations

import json
import unittest

import chess

from chessprof import clone, config, live

_HAS_ENGINE = config.find_engine() is not None
_START_FEN = chess.STARTING_FEN
# White to move; Qd1-h5?? hangs the queen to ...Nf6xh5 (knight on f6 attacks h5).
_BLUNDER_FEN = "rnbqkb1r/pppppppp/5n2/8/8/8/PPPP1PPP/RNBQKBNR w KQkq - 0 1"


def tearDownModule():
    """Shut the shared Stockfish handle down before interpreter exit.

    python-chess 2.0 runs its engine loop on a non-daemon thread, so a
    standalone test process would otherwise wait on it forever at exit
    (threading._shutdown runs before atexit cleanup).
    """
    with clone._ENGINE_LOCK:
        clone._quit_engine()

_POSITION_KEYS = {
    "fen", "cp", "mate", "turn", "n_legal", "depth", "terminal", "best_uci",
    "best_san", "lines", "pv_san", "second_gap_cp",
}


@unittest.skipUnless(_HAS_ENGINE, "Stockfish is not available")
class TestLiveAnalyze(unittest.TestCase):
    def test_legal_e2e4_response(self):
        result = live.analyze_move(_START_FEN, "e2e4", depth=8)

        self.assertTrue(result["ok"])
        self.assertEqual(result["fen_before"], _START_FEN)
        board = chess.Board(_START_FEN)
        board.push(chess.Move.from_uci("e2e4"))
        self.assertEqual(result["fen_after"], board.fen())
        self.assertEqual(result["uci"], "e2e4")
        self.assertEqual(result["san"], "e4")
        self.assertEqual(result["color"], "white")
        self.assertEqual(result["move_num"], 1)
        self.assertEqual(result["depth"], 8)
        self.assertEqual(result["status_after"], "playing")
        self.assertIsNone(result["winner"])

        # Position dicts
        for key in ("before", "after"):
            pos = result[key]
            self.assertIsInstance(pos, dict)
            self.assertTrue(_POSITION_KEYS.issubset(pos.keys()), _POSITION_KEYS - set(pos.keys()))
            self.assertIn(pos["turn"], ("w", "b"))
            self.assertIsInstance(pos["cp"], int)
            self.assertIsInstance(pos["n_legal"], int)
            self.assertIsInstance(pos["lines"], list)
            self.assertIsInstance(pos["pv_san"], list)
            for line in pos["lines"]:
                self.assertIsInstance(line["move"], str)
                self.assertIsInstance(line["san"], str)
                self.assertIsInstance(line["cp"], int)
                self.assertIsInstance(line["pv"], list)
                self.assertIsInstance(line["pv_san"], list)
                self.assertLessEqual(len(line["pv"]), live.MAX_PLIES)
        self.assertEqual(result["before"]["turn"], "w")
        self.assertEqual(result["before"]["n_legal"], 20)
        self.assertEqual(result["after"]["turn"], "b")

        # Eval block
        ev = result["eval"]
        self.assertIsInstance(ev["cp"], int)
        self.assertIn(ev["mate"], (None,) + tuple(range(-20, 21)))
        self.assertIsInstance(ev["win_white"], float)
        self.assertGreaterEqual(ev["win_white"], 0.0)
        self.assertLessEqual(ev["win_white"], 100.0)
        self.assertIsInstance(ev["text"], str)

        # Move block
        mv = result["move"]
        self.assertIn(mv["label"], ("brilliant", "great", "best", "excellent", "good",
                                    "tricky", "inaccuracy", "mistake", "miss", "blunder"))
        self.assertIn(mv["severity"], ("best", "excellent", "good", "inaccuracy", "mistake", "blunder"))
        self.assertIsInstance(mv["acc"], float)
        self.assertIsInstance(mv["delta_win"], float)
        self.assertIsInstance(mv["cp_loss"], float)
        self.assertIsInstance(mv["win_before"], float)
        self.assertIsInstance(mv["win_after"], float)
        self.assertIsInstance(mv["best_uci"], str)
        self.assertIsInstance(mv["best_san"], str)
        self.assertIsInstance(mv["played_is_best"], bool)
        self.assertIsInstance(mv["only_move"], bool)
        for flag in ("missed_mate", "missed_win", "brilliant", "great", "tricky", "sacrifice"):
            self.assertIsInstance(mv[flag], bool, flag)
        self.assertIsInstance(mv["tags"], list)
        self.assertIsInstance(mv["themes"], list)
        self.assertIsInstance(mv["refute_pv_san"], list)
        self.assertTrue(mv["refute_uci"] is None or isinstance(mv["refute_uci"], str))
        self.assertTrue(mv["refute_san"] is None or isinstance(mv["refute_san"], str))
        self.assertIn("engine", result)

        # Strict JSON: plain types only, no NaN / chess objects.
        dumped = json.dumps(result, allow_nan=False)
        self.assertEqual(json.loads(dumped), result)

    def test_illegal_move_raises_value_error(self):
        with self.assertRaises(ValueError):
            live.analyze_move(_START_FEN, "e2e5")

    def test_bad_fen_raises_value_error(self):
        for bad in ("not a fen", "", None, "8/8/8/8/8/8/8/8 w - - 0 1"):
            with self.subTest(fen=bad):
                with self.assertRaises(ValueError):
                    live.analyze_move(bad, "e2e4")

    def test_bad_uci_raises_value_error(self):
        for bad in ("", "zzzz", "e2", "e7e8q"):
            with self.subTest(uci=bad):
                with self.assertRaises(ValueError):
                    live.analyze_move(_START_FEN, bad)

    def test_depth_is_clamped(self):
        result = live.analyze_move(_START_FEN, "e2e4", depth=1)
        self.assertEqual(result["depth"], live.MIN_DEPTH)
        self.assertGreaterEqual(result["before"]["depth"], live.MIN_DEPTH)

    def test_hanging_queen_is_blunder(self):
        board = chess.Board(_BLUNDER_FEN)
        self.assertIn(chess.Move.from_uci("d1h5"), board.legal_moves)

        result = live.analyze_move(_BLUNDER_FEN, "d1h5", depth=8)
        mv = result["move"]
        self.assertIn(mv["severity"], ("mistake", "blunder"), mv)
        self.assertIn(mv["label"], ("mistake", "blunder", "miss"), mv)
        self.assertLess(mv["acc"], 50.0)
        self.assertFalse(mv["played_is_best"])
        self.assertIsNotNone(mv["best_uci"])
        self.assertNotEqual(mv["best_uci"], "d1h5")
        self.assertEqual(result["status_after"], "playing")
        json.dumps(result, allow_nan=False)

    def test_checkmating_move_terminal_after(self):
        # White to move: Qh5xf7 is mate (Scholar's mate pattern); after is terminal.
        fen = "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 0 1"
        board = chess.Board(fen)
        mate_move = chess.Move.from_uci("h5f7")
        self.assertIn(mate_move, board.legal_moves)
        board.push(mate_move)
        self.assertTrue(board.is_checkmate())

        result = live.analyze_move(fen, "h5f7", depth=8)
        self.assertEqual(result["status_after"], "checkmate")
        self.assertEqual(result["winner"], "white")
        after = result["after"]
        self.assertEqual(after["cp"], 12000)
        self.assertEqual(after["mate"], 0)
        self.assertEqual(after["n_legal"], 0)
        self.assertEqual(after["lines"], [])
        self.assertIsNotNone(after["terminal"])
        self.assertIsNone(result["move"]["refute_uci"])
        self.assertIsNone(result["move"]["refute_san"])
        self.assertEqual(result["eval"]["mate"], 0)
        self.assertEqual(result["eval"]["win_white"], 100.0)
        json.dumps(result, allow_nan=False)


class TestLiveValidation(unittest.TestCase):
    """Validation tests that do not need an engine (checked before engine use)."""

    def test_validation_happens_before_engine(self):
        with self.assertRaises(ValueError):
            live.analyze_move("not a fen", "e2e4")
        with self.assertRaises(ValueError):
            live.analyze_move(_START_FEN, "e2e5")
        with self.assertRaises(ValueError):
            live.analyze_move(_START_FEN, "e2e4", depth="abc")


if __name__ == "__main__":
    unittest.main()
