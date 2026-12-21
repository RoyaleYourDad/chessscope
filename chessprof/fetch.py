"""Load a player's complete Chess.com history (cached raw archives + normalized games)."""
from __future__ import annotations

import hashlib
import io
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import chess
import chess.pgn

from . import config

UA = "ChessScope/1.0 (local chess analysis; python-chess)"
API = "https://api.chess.com/pub"


# ----------------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------------
def _get_json(url: str, retries: int = 4, timeout: int = 45):
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:  # noqa: PERF203
            last_err = e
            if e.code == 404:
                raise
            time.sleep(1.2 * (attempt + 1))
        except Exception as e:  # network hiccup
            last_err = e
            time.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch {url}: {last_err}")


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9_-]", "", (value or "").lower()) or "unknown"


def _readable_opening(eco_url: str, eco: str = "") -> tuple[str, str]:
    """Return (full readable name, family) from a Chess.com ECOUrl."""
    if not eco_url:
        return (eco or "Unclassified opening", "Other openings")
    tail = eco_url.rstrip("/").split("/openings/")[-1]
    tail = urllib.parse.unquote(tail)
    name = tail.replace("-", " ").strip()
    if name.strip().lower() in ("undefined", "unknown", "none", ""):
        return ("Unclassified opening", "Other openings")
    tokens = [t for t in tail.split("-") if t]
    stop = {
        "Defense", "Defence", "Game", "Opening", "Attack", "Gambit", "System",
        "Variation", "Counterattack", "Countergambit", "Pianissimo", "Piano",
        "Indian", "Formation", "Development", "Declined", "Accepted",
    }
    fam: list[str] = []
    for i, tok in enumerate(tokens[:4]):
        if re.search(r"\d|\.\.\.", tok):
            break
        fam.append(tok)
        if i >= 1 and tok in stop:
            if tok == "Indian" and len(tokens) > i + 1 and tokens[i + 1] in ("Defense", "Defence", "Game"):
                continue
            break
        if tok in ("Defense", "Defence", "Game", "Opening", "Attack", "Gambit", "System") and len(fam) >= 2:
            break
    family = " ".join(fam) if fam else name
    return (name, family)


def parse_time_control(tc: str) -> tuple[float | None, float]:
    """Chess.com TimeControl header -> (base_seconds | None for daily, increment_seconds)."""
    if not tc:
        return (None, 0.0)
    tc = str(tc).strip()
    if "/" in tc:  # daily, e.g. 1/259200
        return (None, 0.0)
    m = re.match(r"^(\d+(?:\.\d+)?)(?:\+(\d+(?:\.\d+)?))?$", tc)
    if not m:
        return (None, 0.0)
    base = float(m.group(1))
    inc = float(m.group(2)) if m.group(2) else 0.0
    return (base, inc)


_TERM_RULES = [
    ("timeout", ("on time", "time forfeit", "timeout", "ran out of time")),
    ("resignation", ("resign",)),
    ("checkmate", ("checkmate", "checkmated", "by mate")),
    ("abandonment", ("abandon",)),
    ("stalemate", ("stalemate",)),
    ("insufficient material", ("insufficient",)),
    ("repetition", ("repetition", "threefold")),
    ("fifty-move rule", ("50-move", "fifty-move", "50 move")),
    ("agreement", ("agreement", "agreed")),
]


def classify_termination(text: str) -> str:
    t = (text or "").lower()
    for reason, keys in _TERM_RULES:
        if any(k in t for k in keys):
            return reason
    return "other"


def _flatten_headers(headers) -> dict:
    return {str(k): str(v) for k, v in headers.items()}


# ----------------------------------------------------------------------------
# PGN parsing
# ----------------------------------------------------------------------------
def parse_pgn(pgn_text: str) -> dict | None:
    """Parse a Chess.com PGN into a compact, JSON-friendly move list with clocks."""
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_text))
    except Exception:
        return None
    if game is None:
        return None
    headers = _flatten_headers(game.headers)
    start_fen = chess.STARTING_FEN
    if headers.get("SetUp") == "1" and headers.get("FEN"):
        start_fen = headers["FEN"]
    moves = []
    try:
        for idx, node in enumerate(game.mainline()):
            try:
                clk = node.clock()
            except Exception:
                clk = None
            moves.append({
                "ply": idx + 1,
                "uci": node.move.uci(),
                "san": node.san(),
                "clock": round(float(clk), 2) if clk is not None else None,
            })
    except Exception:
        return None
    final_fen = chess.STARTING_FEN
    try:
        final_fen = game.board().fen()
    except Exception:
        pass
    return {
        "headers": headers,
        "start_fen": start_fen,
        "moves": moves,
        "final_fen": final_fen,
        "ply_count": len(moves),
    }


def _result_for(result: str, color: str) -> str:
    if result == "1/2-1/2":
        return "draw"
    if (result == "1-0" and color == "white") or (result == "0-1" and color == "black"):
        return "win"
    return "loss"


def normalize_game(raw: dict, username: str) -> dict | None:
    """Turn one Chess.com archive entry into our normalized game record."""
    if raw.get("rules") not in (None, "chess"):
        return None
    pgn = raw.get("pgn") or ""
    parsed = parse_pgn(pgn)
    if parsed is None or parsed["ply_count"] == 0:
        return None
    headers = parsed["headers"]
    result = headers.get("Result") or (raw.get("white", {}).get("result") and "") or "*"
    white = raw.get("white", {}) or {}
    black = raw.get("black", {}) or {}
    if result in ("", "*"):
        wr = white.get("result", "")
        result = "1-0" if wr == "win" else "0-1" if wr == "loss" else "1/2-1/2"
    wu = (white.get("username") or headers.get("White") or "").strip()
    bu = (black.get("username") or headers.get("Black") or "").strip()
    color = "white" if wu.lower() == username.lower() else "black" if bu.lower() == username.lower() else "white"
    user_is_white = color == "white"
    user_rating = white.get("rating") if user_is_white else black.get("rating")
    opp_rating = black.get("rating") if user_is_white else white.get("rating")
    opp_username = bu if user_is_white else wu
    user_result = _result_for(result, color)
    tc_raw = str(raw.get("time_control") or headers.get("TimeControl") or "")
    base_sec, inc_sec = parse_time_control(tc_raw)
    raw_eco = raw.get("eco") or ""
    eco = headers.get("ECO") or (raw_eco if not raw_eco.startswith("http") else "")
    eco_url = headers.get("ECOUrl") or (raw_eco if raw_eco.startswith("http") else "")
    opening_name, opening_family = _readable_opening(eco_url, eco)
    term_text = raw.get("termination") or headers.get("Termination") or ""
    reason = classify_termination(term_text)
    url = raw.get("url") or headers.get("Link") or ""
    gid = raw.get("uuid") or hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    end_time = int(raw.get("end_time") or 0)
    if not end_time:
        try:
            dt = datetime.strptime(f"{headers.get('UTCDate','1970.01.01')} {headers.get('UTCTime','00:00:00')}", "%Y.%m.%d %H:%M:%S")
            end_time = int(dt.replace(tzinfo=timezone.utc).timestamp())
        except Exception:
            end_time = 0
    start_time = raw.get("start_time")
    if not start_time and end_time:
        # Estimate start from clock consumption when available.
        try:
            secs = (base_sec or 0) + inc_sec * parsed["ply_count"] / 2
            start_time = int(end_time - secs)
        except Exception:
            start_time = end_time
    return {
        "id": str(gid),
        "url": url,
        "username": username.lower(),
        "end_time": end_time,
        "start_time": int(start_time or end_time),
        "date": datetime.fromtimestamp(end_time, tz=timezone.utc).isoformat() if end_time else "",
        "time_class": raw.get("time_class") or "unknown",
        "time_control": tc_raw,
        "base_seconds": base_sec,
        "increment_seconds": inc_sec,
        "rated": bool(raw.get("rated", True)),
        "result": result,
        "user_color": color,
        "user_result": user_result,
        "user_rating": int(user_rating) if user_rating else None,
        "opp_rating": int(opp_rating) if opp_rating else None,
        "opp_username": opp_username,
        "white": {"username": wu, "rating": white.get("rating"), "result": white.get("result")},
        "black": {"username": bu, "rating": black.get("rating"), "result": black.get("result")},
        "eco": eco,
        "eco_url": eco_url,
        "opening": opening_name,
        "opening_family": opening_family,
        "opening_variation": opening_name,
        "termination": term_text,
        "termination_reason": reason,
        "start_fen": parsed["start_fen"],
        "final_fen": parsed["final_fen"],
        "ply_count": parsed["ply_count"],
        "moves": parsed["moves"],
        "pgn": pgn,
    }


# ----------------------------------------------------------------------------
# Public API
# ----------------------------------------------------------------------------
def user_dir(username: str) -> Path:
    return config.GAMES_DIR / _slug(username)


def raw_dir(username: str) -> Path:
    return config.RAW_DIR / _slug(username)


def fetch_user_games(username: str, progress=None, refresh: bool = False) -> dict:
    """Fetch and cache everything for a Chess.com user.

    Returns {"username", "games": [records], "stats": chess.com stats, "profile": lightweight profile}.
    Raw monthly archives are cached so re-runs only hit the network for new months.
    """
    config.ensure_dirs()
    username = username.strip()
    low = username.lower()
    rdir = raw_dir(low)
    rdir.mkdir(parents=True, exist_ok=True)
    gdir = user_dir(low)
    gdir.mkdir(parents=True, exist_ok=True)

    def note(msg, **kw):
        if progress:
            progress("fetching", msg, **kw)

    note(f"Fetching profile and game index for {username}...")
    try:
        profile = _get_json(f"{API}/player/{_slug(low)}")
    except Exception as e:
        raise RuntimeError(f"Chess.com user '{username}' not found ({e})")
    try:
        stats = _get_json(f"{API}/player/{_slug(low)}/stats")
    except Exception:
        stats = {}
    archives_path = rdir / "archives.json"
    archives = _get_json(f"{API}/player/{_slug(low)}/games/archives").get("archives", [])
    archives_path.write_text(json.dumps({"archives": archives}, indent=1), encoding="utf-8")

    raw_games: list[dict] = []
    n_arch = len(archives)
    fetched_any = False
    for i, url in enumerate(archives):
        ym = "/".join(url.rstrip("/").split("/")[-2:])
        p = rdir / f"{ym.replace('/', '-')}.json"
        note(f"Archive {ym} ({i + 1}/{n_arch})", archive_index=i + 1, archive_total=n_arch)
        if refresh or not p.exists():
            try:
                data = _get_json(url)
                p.write_text(json.dumps(data), encoding="utf-8")
                fetched_any = True
                time.sleep(0.12)
            except Exception as e:  # keep going with other months
                note(f"Could not fetch {ym}: {e}")
                continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        raw_games.extend(data.get("games", []))

    note(f"Parsing {len(raw_games)} PGNs...")
    records: dict[str, dict] = {}
    skipped_variants = 0
    for raw in raw_games:
        rec = normalize_game(raw, username)
        if rec is None:
            skipped_variants += 1
            continue
        records[rec["id"]] = rec

    # Write per-game files only when missing or changed (keeps mtimes stable).
    existing_index_path = gdir / "index.json"
    old_index = {}
    if existing_index_path.exists():
        try:
            old = json.loads(existing_index_path.read_text(encoding="utf-8"))
            old_index = {g["id"]: g for g in old.get("games", [])}
        except Exception:
            old_index = {}

    summaries = []
    for gid, rec in records.items():
        gp = gdir / f"{gid}.json"
        old_sig = old_index.get(gid, {}).get("sig")
        new_sig = hashlib.sha1(
            f"{rec['end_time']}|{rec['result']}|{rec['ply_count']}|{rec['user_color']}".encode()
        ).hexdigest()[:12]
        if not gp.exists() or old_sig != new_sig:
            gp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        summary = {k: rec[k] for k in (
            "id", "url", "end_time", "start_time", "date", "time_class", "time_control",
            "base_seconds", "increment_seconds", "rated", "result", "user_color",
            "user_result", "user_rating", "opp_rating", "opp_username", "eco", "eco_url",
            "opening", "opening_family", "opening_variation", "termination",
            "termination_reason", "ply_count", "final_fen",
        )}
        summary["sig"] = new_sig
        summaries.append(summary)
    summaries.sort(key=lambda g: g["end_time"])

    # Drop stale game files that no longer belong to the history.
    valid = set(records)
    for p in gdir.glob("*.json"):
        if p.stem not in valid and p.name != "index.json":
            try:
                p.unlink()
            except Exception:
                pass

    index = {
        "username": username,
        "updated_at": int(time.time()),
        "games": summaries,
        "stats": stats,
        "meta": {
            "joined": profile.get("joined"),
            "followers": profile.get("followers"),
            "country": profile.get("country"),
            "skipped_non_standard": skipped_variants,
            "archives": n_arch,
            "archive_fetched_new": fetched_any,
        },
    }
    existing_index_path.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    note(f"Loaded {len(summaries)} standard games")
    return {"username": username, "index": index, "records": list(records.values())}


def load_index(username: str) -> dict | None:
    p = user_dir(username) / "index.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def load_game_record(username: str, game_id: str) -> dict | None:
    p = user_dir(username) / f"{game_id}.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def load_games_with_moves(username: str) -> list[dict]:
    idx = load_index(username)
    if not idx:
        return []
    out = []
    for s in idx.get("games", []):
        rec = load_game_record(username, s["id"])
        if rec:
            out.append(rec)
    return out


# urllib.parse used in _readable_opening
import urllib.parse  # noqa: E402
