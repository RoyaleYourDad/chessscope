"""One-off PGN analysis helpers.

A one-off PGN never touches the cached Chess.com history or profile analyses:
it is parsed, analysed against a chosen player/colour and stored separately
under ``data/custom`` so it can be opened in the game viewer and then forgotten.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone

import chess
import chess.pgn

from . import config, fetch

# python-chess logs a noisy traceback-style error for illegal SAN input; we turn
# that into a clean PgnError below instead.
logging.getLogger("chess.pgn").setLevel(logging.CRITICAL)

MAX_PGN_CHARS = 1_500_000
MAX_PLIES = 600
CUSTOM_TOKEN_RE = re.compile(r"^[a-f0-9]{8,32}$")

_ALLOWED_VARIANTS = {"", "standard", "chess", "normal", "from position"}


class PgnError(ValueError):
    """A user-facing PGN validation error."""


def _name(value: str, fallback: str) -> str:
    value = re.sub(r"\s+", " ", str(value or "")).strip()
    if not value or value in ("?", "-"):
        return fallback
    return value[:80]


def _parse_int(value) -> int | None:
    try:
        n = int(str(value).strip())
        return n if n > 0 else None
    except Exception:
        return None


def _parse_pgn_date(headers) -> tuple[int, str]:
    date_raw = ""
    for key in ("UTCDate", "Date"):
        candidate = str(headers.get(key) or "").strip()
        if re.match(r"^\d{4}\.\d{2}\.\d{2}$", candidate):
            date_raw = candidate
            break
    if not date_raw:
        return 0, ""
    time_raw = str(headers.get("UTCTime") or "00:00:00").strip()
    if not re.match(r"^\d{2}:\d{2}:\d{2}$", time_raw):
        time_raw = "00:00:00"
    try:
        dt = datetime.strptime(f"{date_raw} {time_raw}", "%Y.%m.%d %H:%M:%S").replace(tzinfo=timezone.utc)
        return int(dt.timestamp()), dt.isoformat()
    except Exception:
        return 0, ""


def _side_result(result: str, color: str) -> str:
    if result == "1/2-1/2":
        return "draw"
    if result == "1-0":
        return "win" if color == "white" else "loss"
    if result == "0-1":
        return "win" if color == "black" else "loss"
    return ""


def _time_class(base_sec: float | None, tc_raw: str) -> str:
    if base_sec is None:
        return "daily" if tc_raw else "unknown"
    if base_sec < 180:
        return "bullet"
    if base_sec < 600:
        return "blitz"
    if base_sec < 1800:
        return "rapid"
    return "classical"


def _opening_info(headers) -> tuple[str, str, str]:
    """Return (opening name, opening family, ECOUrl)."""
    eco = str(headers.get("ECO") or "").strip()
    eco_url = str(headers.get("ECOUrl") or "").strip()
    if not eco_url:
        link = str(headers.get("Link") or "").strip()
        if "/openings/" in link:
            eco_url = link
    opening_header = re.sub(r"\s+", " ", str(headers.get("Opening") or "").strip())
    if opening_header in ("?", "-"):
        opening_header = ""
    if eco_url:
        name, family = fetch._readable_opening(eco_url, eco)
        if opening_header:
            name = opening_header
            family = opening_header.split(":")[0].strip() or family
        return name, family, eco_url
    if opening_header:
        family = opening_header.split(":")[0].strip() or "Other openings"
        return opening_header, family, ""
    return "Unclassified opening", "Other openings", ""


def _result_from_board(board: chess.Board) -> str:
    try:
        outcome = board.outcome(claim_draw=True)
    except Exception:
        outcome = None
    if outcome is None or outcome.winner is None:
        return "1/2-1/2" if outcome is not None else "*"
    return "1-0" if outcome.winner == chess.WHITE else "0-1"


def parse_pgn_game(pgn_text: str) -> dict:
    """Parse and validate one standard-chess PGN game.

    Returns the public metadata plus a full normalized game record for the
    chosen player. Raises PgnError with a readable message when the input is
    empty, contains several games, has non-standard chess or illegal moves.
    """
    if not isinstance(pgn_text, str):
        raise PgnError("PGN must be text.")
    text = pgn_text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff").strip()
    if not text:
        raise PgnError("Paste a PGN or upload a .pgn file first.")
    if len(text) > MAX_PGN_CHARS:
        raise PgnError("PGN is too large (max 1.5 MB for one-off analysis).")

    stream = io.StringIO(text)
    try:
        game = chess.pgn.read_game(stream)
    except Exception as e:
        raise PgnError(f"Could not read PGN: {e}")
    if game is None:
        raise PgnError("No chess game was found in that PGN.")

    # One-off analysis intentionally handles exactly one game at a time.
    try:
        extra = chess.pgn.read_game(stream)
    except Exception:
        extra = None
    if extra is not None:
        raise PgnError("This PGN contains more than one game. One-off analysis handles a single game at a time — paste or upload just one.")

    headers = {str(k): str(v) for k, v in game.headers.items()}
    variant = (headers.get("Variant") or "").strip().lower()
    if variant not in _ALLOWED_VARIANTS:
        raise PgnError(f"Unsupported variant '{headers.get('Variant')}'. Only standard chess PGNs can be analysed.")
    if game.errors:
        first = game.errors[0]
        msg = str(first).splitlines()[0][:180]
        raise PgnError(f"PGN has illegal or malformed moves: {msg}")

    try:
        board = game.board()
    except Exception as e:
        raise PgnError(f"Invalid starting position in PGN: {e}")
    start_fen = board.fen()

    moves: list[dict] = []
    try:
        for idx, node in enumerate(game.mainline()):
            mv = node.move
            if mv is None or mv not in board.legal_moves:
                raise PgnError(f"Illegal move at ply {idx + 1}: {node.san() if node else '?'}")
            try:
                san = board.san(mv)
            except Exception:
                san = node.san()
            try:
                clk = node.clock()
            except Exception:
                clk = None
            moves.append({
                "ply": idx + 1,
                "uci": mv.uci(),
                "san": san,
                "clock": round(float(clk), 2) if clk is not None else None,
            })
            board.push(mv)
    except PgnError:
        raise
    except Exception as e:
        raise PgnError(f"Could not replay PGN moves: {e}")

    if not moves:
        raise PgnError("That PGN contains no moves to analyse.")
    if len(moves) > MAX_PLIES:
        raise PgnError(f"That PGN has {len(moves)} plies; one-off analysis supports up to {MAX_PLIES} plies per game.")

    result = (headers.get("Result") or "*").strip()
    if result not in ("1-0", "0-1", "1/2-1/2"):
        result = _result_from_board(board)
        if result == "1/2-1/2" and not board.is_game_over(claim_draw=True):
            result = "*"

    white_name = _name(headers.get("White"), "White")
    black_name = _name(headers.get("Black"), "Black")
    white_rating = _parse_int(headers.get("WhiteElo"))
    black_rating = _parse_int(headers.get("BlackElo"))
    tc_raw = str(headers.get("TimeControl") or "").strip()
    if tc_raw in ("-", "?"):
        tc_raw = ""
    base_sec, inc_sec = fetch.parse_time_control(tc_raw)
    opening, opening_family, eco_url = _opening_info(headers)
    eco = str(headers.get("ECO") or "").strip()
    if eco in ("?", "-"):
        eco = ""
    end_time, iso_date = _parse_pgn_date(headers)
    url = str(headers.get("Link") or headers.get("GameURL") or "").strip()
    if not url:
        site = str(headers.get("Site") or "").strip()
        url = site if site.startswith(("http://", "https://")) else ""
    term_text = str(headers.get("Termination") or "").strip()
    if term_text in ("?", "-"):
        term_text = ""
    reason = fetch.classify_termination(term_text) if term_text else "other"
    if reason == "other":
        reason = ""
        try:
            outcome = board.outcome(claim_draw=True)
            if outcome is not None and outcome.termination is not None:
                reason = outcome.termination.name.lower()
        except Exception:
            reason = ""
    date_value = iso_date or ""
    pgn_uid = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
    return {
        "headers": headers,
        "white": {"name": white_name, "rating": white_rating},
        "black": {"name": black_name, "rating": black_rating},
        "white_rating": white_rating,
        "black_rating": black_rating,
        "result": result,
        "plies": moves,
        "opening": opening,
        "opening_family": opening_family,
        "eco": eco,
        "eco_url": eco_url,
        "url": url,
        "date": date_value,
        "end_time": end_time,
        "time_control": tc_raw,
        "time_class": _time_class(base_sec, tc_raw),
        "base_seconds": base_sec,
        "increment_seconds": inc_sec,
        "termination": term_text,
        "termination_reason": reason,
        "start_fen": start_fen,
        "final_fen": board.fen(),
        "pgn_uid": pgn_uid,
        "event": str(headers.get("Event") or "").strip() if str(headers.get("Event") or "").strip() not in ("?", "-") else "",
    }


def preview_from_parsed(parsed: dict) -> dict:
    return {
        "white": parsed["white"],
        "black": parsed["black"],
        "result": parsed["result"],
        "ply_count": len(parsed["plies"]),
        "opening": parsed["opening"],
        "opening_family": parsed["opening_family"],
        "eco": parsed["eco"],
        "date": parsed["date"][:10],
        "event": parsed["event"],
        "time_class": parsed["time_class"],
        "time_control": parsed["time_control"],
        "termination_reason": parsed["termination_reason"],
        "clock_available": any(m.get("clock") is not None for m in parsed["plies"]),
    }


def inspect_pgn(pgn_text: str) -> dict:
    """Validate and summarize a PGN before analysis starts."""
    parsed = parse_pgn_game(pgn_text)
    return preview_from_parsed(parsed)


def build_custom_game(pgn_text: str, user_color: str, game_id: str | None = None) -> tuple[dict, dict]:
    """Build a normalized game record for the selected player.

    Returns ``(game_record, parsed)``. The record has exactly the shape the
    analysis engine and game viewer already understand, but is never added to
    the cached Chess.com index or analysis folders.
    """
    color = (user_color or "").strip().lower()
    if color not in ("white", "black"):
        raise PgnError("Choose whether to analyse White or Black.")
    parsed = parse_pgn_game(pgn_text)
    w = parsed["white"]
    b = parsed["black"]
    selected = w if color == "white" else b
    opponent = b if color == "white" else w
    token = game_id or uuid.uuid4().hex[:12]
    result = parsed["result"]
    user_result = _side_result(result, color)
    if result == "*":
        user_result = "unfinished"
    rec = {
        "id": f"pgn-{token}",
        "url": parsed["url"],
        "username": selected["name"].lower(),
        "end_time": parsed["end_time"],
        "start_time": parsed["end_time"],
        "date": parsed["date"],
        "time_class": parsed["time_class"],
        "time_control": parsed["time_control"],
        "base_seconds": parsed["base_seconds"],
        "increment_seconds": parsed["increment_seconds"],
        "rated": False,
        "result": result,
        "user_color": color,
        "user_result": user_result,
        "user_rating": selected["rating"],
        "opp_rating": opponent["rating"],
        "opp_username": opponent["name"],
        "white": {
            "username": w["name"], "rating": w["rating"], "result": _side_result(result, "white"),
        },
        "black": {
            "username": b["name"], "rating": b["rating"], "result": _side_result(result, "black"),
        },
        "eco": parsed["eco"],
        "eco_url": parsed["eco_url"],
        "opening": parsed["opening"],
        "opening_family": parsed["opening_family"],
        "opening_variation": parsed["opening"],
        "termination": parsed["termination"],
        "termination_reason": parsed["termination_reason"],
        "start_fen": parsed["start_fen"],
        "final_fen": parsed["final_fen"],
        "ply_count": len(parsed["plies"]),
        "moves": parsed["plies"],
        "pgn": pgn_text,
        "custom": True,
    }
    return rec, parsed


# ----------------------------------------------------------------------------
# Ephemeral storage for finished one-off analyses
# ----------------------------------------------------------------------------
def custom_path(token: str):
    return config.CUSTOM_DIR / f"{token}.json"


def save_custom_result(token: str, game: dict, analysis: dict) -> None:
    config.ensure_dirs()
    _prune_custom_results()
    payload = {
        "token": token,
        "created_at": int(time.time()),
        "game": game,
        "analysis": analysis,
        "custom": True,
    }
    p = custom_path(token)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def load_custom_result(token: str) -> dict | None:
    if not CUSTOM_TOKEN_RE.match(token or ""):
        return None
    p = custom_path(token)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or not data.get("game") or not data.get("analysis"):
        return None
    return data


def _prune_custom_results(max_files: int = 30, max_age_sec: int = 7 * 86400) -> None:
    try:
        files = sorted(config.CUSTOM_DIR.glob("*.json"), key=lambda q: q.stat().st_mtime, reverse=True)
    except Exception:
        return
    now = time.time()
    for i, p in enumerate(files):
        try:
            too_old = now - p.stat().st_mtime > max_age_sec
            if i >= max_files or too_old:
                p.unlink()
        except Exception:
            continue
