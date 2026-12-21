"""Load a Chess.com player's games lazily, newest-first, with a monthly archive cache.

Chess.com publishes games in monthly archives. Fetching walks those archives
from newest to oldest and stops as soon as the requested number of matching
games is available (when ``max_games`` is given) or the date range is covered.
Asking for "last 50" of a 10,000-game account therefore only downloads the
newest month or two instead of the full history. Every downloaded archive is
cached raw and normalized into the local index; later requests reuse it
without touching the network for months that are already ingested.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import chess
import chess.pgn

from . import config, filters

UA = "ChessScope/1.0 (local chess analysis; python-chess)"
API = "https://api.chess.com/pub"

# How long a cached copy of the current month's archive is considered fresh.
# The current month is still being played, so it is re-checked after this.
CURRENT_MONTH_TTL = 600

MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
ARCHIVE_URL_RE = re.compile(r"/games/(\d{4})/(\d{1,2})/?$")

SUMMARY_KEYS = (
    "id", "url", "end_time", "start_time", "date", "time_class", "time_control",
    "base_seconds", "increment_seconds", "rated", "result", "user_color",
    "user_result", "user_rating", "opp_rating", "opp_username", "eco", "eco_url",
    "opening", "opening_family", "opening_variation", "termination",
    "termination_reason", "ply_count", "final_fen",
)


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
# Month / archive helpers
# ----------------------------------------------------------------------------
def parse_archive_url(url: str) -> tuple[int, int] | None:
    """Extract (year, month) from a Chess.com archive URL."""
    m = ARCHIVE_URL_RE.search(str(url or "").strip())
    if not m:
        return None
    year, month = int(m.group(1)), int(m.group(2))
    if year < 2000 or not (1 <= month <= 12):
        return None
    return (year, month)


def archive_months(archives) -> list[tuple[str, str]]:
    """Normalize the API archive listing to [(YYYY-MM, url)] oldest -> newest."""
    found: dict[str, str] = {}
    for url in archives or []:
        ym = parse_archive_url(url)
        if not ym:
            continue
        found[f"{ym[0]:04d}-{ym[1]:02d}"] = str(url)
    return [(k, found[k]) for k in sorted(found)]


def month_of(ts) -> str | None:
    """UTC 'YYYY-MM' for an epoch timestamp (None when missing/invalid)."""
    try:
        t = int(ts)
    except (TypeError, ValueError):
        return None
    if t <= 0:
        return None
    return datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m")


def current_month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _current_month_stale(key: str, raw_path: Path, now_key: str, now: float) -> bool:
    """The current month's archive keeps growing, so refresh it after a short TTL."""
    if key != now_key:
        return False
    try:
        age = now - raw_path.stat().st_mtime
    except OSError:
        return True
    return age >= CURRENT_MONTH_TTL


def _candidate_months(all_keys: list[str], flt: dict) -> tuple[list[str], str | None, str | None]:
    """Archive months inside the filter's date range, newest first."""
    since_m = month_of(flt.get("since"))
    until_m = month_of(flt.get("until"))
    cands = [
        k for k in reversed(all_keys)
        if (since_m is None or k >= since_m) and (until_m is None or k <= until_m)
    ]
    return cands, since_m, until_m


def _game_sig(rec: dict) -> str:
    return hashlib.sha1(
        f"{rec['end_time']}|{rec['result']}|{rec['ply_count']}|{rec['user_color']}".encode()
    ).hexdigest()[:12]


def _normalize_selection(since, until, time_classes, color, rated_only, max_games) -> tuple[dict, int | None]:
    flt = filters.normalize_filters(
        since=since, until=until, time_classes=time_classes, color=color, rated_only=rated_only,
    )
    cap: int | None = None
    if max_games not in (None, ""):
        try:
            cap = int(max_games)
        except (TypeError, ValueError):
            raise ValueError("max_games must be a positive whole number")
        if cap < 1:
            raise ValueError("max_games must be at least 1")
    return flt, cap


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
# Local cache (raw archives + normalized index)
# ----------------------------------------------------------------------------
def user_dir(username: str) -> Path:
    return config.GAMES_DIR / _slug(username)


def raw_dir(username: str) -> Path:
    return config.RAW_DIR / _slug(username)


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


def _load_cache(low: str, rdir: Path) -> tuple[dict, dict[str, list[dict]], dict[str, dict]]:
    """Load the previous index and group its summaries by archive month.

    Returns (old_index, games_by_month, months_meta). `months_meta` only
    contains months known to be fully ingested. Legacy indexes (built by the
    old full-history fetch, before month markers existed) are recognised by
    their raw archive files, which the old fetch always wrote.
    """
    old_index = load_index(low) or {}
    meta = old_index.get("meta") or {}
    months_meta: dict[str, dict] = {}
    raw_meta = meta.get("months")
    if isinstance(raw_meta, dict):
        for k, v in raw_meta.items():
            if MONTH_RE.match(str(k)) and isinstance(v, dict):
                months_meta[str(k)] = dict(v)

    games_by_month: dict[str, list[dict]] = {}
    for g in old_index.get("games") or []:
        mk = g.get("archive") or month_of(g.get("end_time"))
        if not mk:
            continue
        g.setdefault("archive", mk)
        games_by_month.setdefault(mk, []).append(g)

    if not months_meta and old_index.get("games") and rdir.exists():
        legacy_skipped = int(meta.get("skipped_non_standard") or 0)
        for p in sorted(rdir.glob("*.json")):
            if p.stem == "archives" or not MONTH_RE.match(p.stem):
                continue
            months_meta[p.stem] = {"games": len(games_by_month.get(p.stem, [])), "legacy": True}
        if months_meta and legacy_skipped:
            # Keep the old aggregate skip count on one month so totals stay accurate.
            months_meta[max(months_meta)]["skipped_non_standard"] = legacy_skipped
    return old_index, games_by_month, months_meta


def _ingest_archive(data: dict, username: str, gdir: Path, archive_key: str, old_by_id: dict[str, dict]) -> tuple[list[dict], dict, set[str]]:
    """Normalize every standard game in one raw monthly archive.

    Per-game JSON files are written only when missing or changed so mtimes stay
    stable. Returns (summaries, month_meta, seen_ids).
    """
    by_id: dict[str, dict] = {}
    skipped = 0
    for raw in data.get("games") or []:
        rec = normalize_game(raw, username)
        if rec is None:
            skipped += 1
            continue
        by_id[rec["id"]] = rec
    summaries: list[dict] = []
    for gid, rec in by_id.items():
        sig = _game_sig(rec)
        gp = gdir / f"{gid}.json"
        if not gp.exists() or (old_by_id.get(gid) or {}).get("sig") != sig:
            gp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        summary = {k: rec[k] for k in SUMMARY_KEYS}
        summary["sig"] = sig
        summary["archive"] = archive_key
        summaries.append(summary)
    summaries.sort(key=lambda g: (g.get("end_time") or 0, str(g.get("id") or "")))
    return summaries, {"games": len(summaries), "skipped_non_standard": skipped}, set(by_id)


def archive_coverage(index: dict | None) -> dict:
    """Summarise how much of a player's Chess.com history is cached locally."""
    idx = index or {}
    meta = idx.get("meta") or {}
    months = meta.get("months")
    archives = meta.get("archives")
    cached_months = len(months) if isinstance(months, dict) else None
    if cached_months is None:
        # Legacy index (before incremental fetching): whole history was fetched.
        cached_months = archives
        complete = bool(archives)
    elif "history_complete" in meta:
        complete = bool(meta.get("history_complete"))
    else:
        complete = archives is not None and cached_months >= int(archives or 0)
    return {
        "cached_months": cached_months,
        "archives": archives,
        "history_complete": complete,
        "partial": (not complete) and bool(archives),
        "cached_from": meta.get("cached_from"),
        "cached_to": meta.get("cached_to"),
        "archives_earliest": meta.get("archives_earliest"),
        "archives_latest": meta.get("archives_latest"),
        "cached_games": len(idx.get("games") or []),
    }


def _player_and_archives(low: str, rdir: Path, *, allow_cached_archives: bool, note=None) -> tuple[dict, list[tuple[str, str]]]:
    """Fetch the player profile and archive listing (the only calls a preview needs)."""
    try:
        profile = _get_json(f"{API}/player/{_slug(low)}")
    except Exception as e:
        raise RuntimeError(f"Chess.com user '{low}' not found ({e})")
    try:
        archives_raw = _get_json(f"{API}/player/{_slug(low)}/games/archives").get("archives", [])
    except Exception as e:
        cached = rdir / "archives.json"
        archives_raw = None
        if allow_cached_archives and cached.exists():
            try:
                archives_raw = json.loads(cached.read_text(encoding="utf-8")).get("archives", [])
            except Exception:
                archives_raw = None
            if archives_raw and note:
                note("Could not refresh the archive list; using the cached list.")
        if archives_raw is None:
            raise RuntimeError(f"Could not list game archives for '{low}': {e}")
    return profile, archive_months(archives_raw)


# ----------------------------------------------------------------------------
# Public API: selection-driven incremental fetch
# ----------------------------------------------------------------------------
def fetch_user_games(
    username: str,
    progress=None,
    refresh: bool = False,
    *,
    since=None,
    until=None,
    time_classes=None,
    color=None,
    rated_only: bool = False,
    max_games: int | None = None,
) -> dict:
    """Fetch the Chess.com games needed for one selection, newest-first and lazily.

    The selection criteria decide *which* monthly archives are downloaded:

    * ``since`` / ``until`` limit the archive months considered;
    * ``max_games`` stops the newest-first scan as soon as that many matching
      games are available (from the local cache or freshly downloaded months);
    * ``time_classes`` / ``color`` / ``rated_only`` decide which games match.

    Without a cap or date bound the whole history is fetched (full profile).
    Every archive that is read gets normalized into the local index; months
    already ingested are reused without contact with Chess.com. ``refresh``
    re-downloads the examined archives before deciding whether to re-index.

    Returns ``{"username", "index", "records", "selected", "filters", "fetch"}``
    where ``records`` are full game records for the selected games (oldest to
    newest) and ``fetch`` describes what was examined/downloaded.
    """
    config.ensure_dirs()
    username = (username or "").strip()
    if not username:
        raise ValueError("Username is required")
    low = username.lower()
    flt, cap = _normalize_selection(since, until, time_classes, color, rated_only, max_games)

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
    try:
        archives_raw = _get_json(f"{API}/player/{_slug(low)}/games/archives").get("archives", [])
    except Exception as e:
        cached = rdir / "archives.json"
        archives_raw = None
        if cached.exists():
            try:
                archives_raw = json.loads(cached.read_text(encoding="utf-8")).get("archives", [])
            except Exception:
                archives_raw = None
            if archives_raw:
                note("Could not refresh the archive list; using the cached list.")
        if archives_raw is None:
            raise RuntimeError(f"Could not list game archives for '{username}': {e}")
    (rdir / "archives.json").write_text(json.dumps({"archives": archives_raw}, indent=1), encoding="utf-8")

    archives = archive_months(archives_raw)  # [(YYYY-MM, url)] oldest -> newest
    all_keys = [k for k, _ in archives]
    url_by_key = dict(archives)
    now_key = current_month()
    now = time.time()

    old_index, games_by_month, months_meta = _load_cache(low, rdir)
    old_by_id = {g["id"]: g for g in (old_index.get("games") or []) if g.get("id")}
    old_meta = old_index.get("meta") or {}
    candidates, since_m, until_m = _candidate_months(all_keys, flt)

    new_summaries: dict[str, list[dict]] = {}
    new_meta: dict[str, dict] = {}
    removed_ids: set[str] = set()
    months_examined: list[str] = []
    months_downloaded: list[str] = []
    skipped_months: dict[str, str] = {}
    matches: list[dict] = []
    stopped_early = False
    fetched_any = False

    for pos, key in enumerate(candidates):
        p = rdir / f"{key}.json"
        ingested = key in months_meta
        stale_current = _current_month_stale(key, p, now_key, now)
        need_network = bool(refresh or stale_current or not p.exists())
        downloaded = False
        raw_changed = False

        if need_network:
            verb = "Refreshing" if p.exists() else "Fetching"
            note(f"{verb} archive {key} ({pos + 1}/{len(candidates)} newest-first)",
                 archive=key, archive_index=pos + 1, archive_total=len(candidates))
            try:
                fresh = _get_json(url_by_key[key])
            except Exception as e:
                if p.exists():
                    note(f"Could not fetch {key} ({e}); using the local cached copy")
                elif ingested:
                    note(f"Could not fetch {key} ({e}); using cached games for this month")
                else:
                    note(f"Could not fetch {key}: {e}")
                    skipped_months[key] = str(e)
                    continue
            else:
                text = json.dumps(fresh)
                try:
                    old_text = p.read_text(encoding="utf-8") if p.exists() else None
                except Exception:
                    old_text = None
                raw_changed = old_text != text
                if raw_changed:
                    p.write_text(text, encoding="utf-8")
                downloaded = True
                fetched_any = True
                months_downloaded.append(key)
                if pos < len(candidates) - 1:
                    time.sleep(0.12)

        if ingested and not raw_changed:
            # Already indexed and unchanged (or the network refresh failed): reuse.
            months_examined.append(key)
            matches.extend(filters.filter_games(games_by_month.get(key, []), flt))
            if cap and len(matches) >= cap:
                stopped_early = True
                break
            continue

        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            if ingested:
                note(f"Could not read archive {key} ({e}); using cached games for this month")
                months_examined.append(key)
                matches.extend(filters.filter_games(games_by_month.get(key, []), flt))
                if cap and len(matches) >= cap:
                    stopped_early = True
                    break
                continue
            note(f"Could not read archive {key}: {e}")
            skipped_months[key] = str(e)
            continue

        note(f"Indexing archive {key} ({len(data.get('games') or [])} games)")
        old_ids = {g["id"] for g in games_by_month.get(key, [])}
        summaries, mm, seen_ids = _ingest_archive(data, username, gdir, key, old_by_id)
        new_summaries[key] = summaries
        new_meta[key] = {**mm, "fetched_at": int(time.time()), "source": "download" if downloaded else "cache"}
        removed_ids |= (old_ids - seen_ids)
        months_examined.append(key)
        matches.extend(filters.filter_games(summaries, flt))
        if cap and len(matches) >= cap:
            stopped_early = True
            break

    # ---- merge newly read months with the untouched parts of the cache ----
    kept_meta = {k: v for k, v in months_meta.items() if k not in new_summaries}
    merged_by_month: dict[str, list[dict]] = dict(games_by_month)
    merged_by_month.update(new_summaries)
    merged_meta: dict[str, dict] = {**kept_meta, **new_meta}

    summaries_all: list[dict] = []
    for k in sorted(merged_by_month):
        summaries_all.extend(merged_by_month[k])
    summaries_all.sort(key=lambda g: (g.get("end_time") or 0, str(g.get("id") or "")))
    valid_ids = {g.get("id") for g in summaries_all}
    for gid in removed_ids:
        if gid and gid not in valid_ids:
            try:
                (gdir / f"{gid}.json").unlink()
            except OSError:
                pass

    ingested_keys = sorted(merged_meta.keys())
    missing_keys = [k for k in all_keys if k not in merged_meta]
    skipped_total = 0
    for m in merged_meta.values():
        try:
            skipped_total += int((m or {}).get("skipped_non_standard") or 0)
        except Exception:
            continue
    if not skipped_total and old_meta.get("skipped_non_standard"):
        skipped_total = int(old_meta.get("skipped_non_standard") or 0)
    history_complete = not missing_keys

    index = {
        "username": username,
        "updated_at": int(time.time()),
        "games": summaries_all,
        "stats": stats,
        "meta": {
            "joined": profile.get("joined"),
            "followers": profile.get("followers"),
            "country": profile.get("country"),
            "name": profile.get("name"),
            "skipped_non_standard": skipped_total,
            "archives": len(all_keys),
            "archive_fetched_new": fetched_any,
            "archives_earliest": all_keys[0] if all_keys else None,
            "archives_latest": all_keys[-1] if all_keys else None,
            "months": merged_meta,
            "cached_months": len(ingested_keys),
            "cached_from": ingested_keys[0] if ingested_keys else None,
            "cached_to": ingested_keys[-1] if ingested_keys else None,
            "history_complete": history_complete,
            "partial": not history_complete,
        },
    }
    tmp = gdir / "index.json.tmp"
    tmp.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(gdir / "index.json")

    # ---- final selection: newest N matching games (ascending by end_time) ----
    matches.sort(key=lambda g: (g.get("end_time") or 0, str(g.get("id") or "")))
    matched_before_cap = len(matches)
    selected = matches[-cap:] if cap else matches
    records: list[dict] = []
    for s in selected:
        rec = load_game_record(low, s["id"])
        if rec is not None:
            records.append(rec)
    missing_files = len(selected) - len(records)

    if not candidates:
        stop_reason = "no_archives"
    elif stopped_early:
        stop_reason = "max_games"
    else:
        stop_reason = "range_exhausted"

    fetch_info = {
        "archives_total": len(all_keys),
        "archives_earliest": all_keys[0] if all_keys else None,
        "archives_latest": all_keys[-1] if all_keys else None,
        "cached_months": len(ingested_keys),
        "history_complete": history_complete,
        "months_examined": months_examined,
        "months_downloaded": months_downloaded,
        "months_ingested": list(new_summaries.keys()),
        "months_skipped": skipped_months,
        "stopped_early": stopped_early,
        "stop_reason": stop_reason,
        "matched_before_cap": matched_before_cap,
        "selected": len(records),
        "max_games": cap,
        "filters": flt,
        "range": {"since_month": since_m, "until_month": until_m},
    }

    if not candidates:
        note("No monthly archives fall inside the selected date range.")
    elif stopped_early:
        note(f"Found {matched_before_cap} matching game(s) in {len(months_examined)} monthly archive(s) — "
             f"stopped fetching early (newest {cap} selected).")
    elif candidates:
        note(f"Scanned {len(months_examined)} monthly archive(s) in range: {matched_before_cap} matching game(s), "
             f"{len(months_downloaded)} archive(s) downloaded.")
    if missing_files:
        note(f"Warning: {missing_files} selected game file(s) were missing from the local cache.")
    arch_total_label = str(len(all_keys)) if all_keys else "?"
    note(f"Local cache: {len(summaries_all)} game(s) from {len(ingested_keys)}/{arch_total_label} monthly archive(s) "
         f"({'partial history' if not history_complete else 'full history'}).")
    note(f"Selected {len(records)} game(s) for analysis.")
    return {
        "username": username, "index": index, "records": records, "selected": selected,
        "filters": flt, "fetch": fetch_info,
    }


def preview_fetch(
    username: str,
    *,
    since=None,
    until=None,
    time_classes=None,
    color=None,
    rated_only: bool = False,
    max_games: int | None = None,
) -> dict:
    """Describe what ``fetch_user_games`` would read and download for a selection.

    Only the player profile and the archive listing are requested from
    Chess.com; no monthly archive is downloaded. The result lists the cached
    months that will be read and, when the local cache is not enough/complete,
    which months will be processed or downloaded if the scan reaches them.
    """
    username = (username or "").strip()
    if not username:
        raise ValueError("Username is required")
    low = username.lower()
    flt, cap = _normalize_selection(since, until, time_classes, color, rated_only, max_games)
    rdir = raw_dir(low)
    profile, archives = _player_and_archives(low, rdir, allow_cached_archives=True)
    all_keys = [k for k, _ in archives]
    idx = load_index(low) or {}
    _, games_by_month, months_meta = _load_cache(low, rdir)
    candidates, since_m, until_m = _candidate_months(all_keys, flt)
    now_key = current_month()
    now = time.time()

    def month_source(key: str) -> str:
        if key in months_meta:
            return "cached"
        return "raw_cache" if (rdir / f"{key}.json").exists() else "download"

    month_matches: dict[str, int] = {}
    cached_matches_in_range = 0
    for key in candidates:
        if key in months_meta:
            c = len(filters.filter_games(games_by_month.get(key, []), flt))
            month_matches[key] = c
            cached_matches_in_range += c

    missing_ingested = [k for k in candidates if k not in months_meta]
    raw_only = [k for k in missing_ingested if (rdir / f"{k}.json").exists()]
    downloads_all = [k for k in missing_ingested if k not in raw_only]

    result: dict = {
        "username": username,
        "display_name": profile.get("name") or username,
        "avatar": profile.get("avatar"),
        "archives_total": len(all_keys),
        "archives_earliest": all_keys[0] if all_keys else None,
        "archives_latest": all_keys[-1] if all_keys else None,
        "cached_months_total": len(months_meta),
        "cached_games_total": len(idx.get("games") or []),
        "cached_matches_in_range": cached_matches_in_range,
        "cached_months_in_range": len(candidates) - len(missing_ingested),
        "range": {
            "from": candidates[-1] if candidates else None,
            "to": candidates[0] if candidates else None,
            "months": len(candidates),
            "since_month": since_m,
            "until_month": until_m,
        },
        "cap": cap,
        "full_history": cap is None and since_m is None and until_m is None,
        "no_archives_in_range": len(candidates) == 0,
    }

    if cap is None:
        # Every candidate month must be read; non-ingested ones get processed/downloaded.
        cached_reads = [{"month": k, "matching": month_matches[k]} for k in candidates if k in months_meta]
        result.update({
            "mode": "range",
            "cached_reads": cached_reads,
            "prefix": [],
            "prefix_matching": cached_matches_in_range,
            "sufficient_from_cache": False,
            "next_month": missing_ingested[0] if missing_ingested else None,
            "next_source": month_source(missing_ingested[0]) if missing_ingested else None,
            "remaining_months": len(missing_ingested),
            "to_process": missing_ingested,
            "to_process_from_raw_cache": raw_only,
            "to_download": downloads_all,
            "will_read_all_range": True,
            "current_month_refresh": bool(
                candidates and candidates[0] == now_key and _current_month_stale(now_key, rdir / f"{now_key}.json", now_key, now)
            ),
        })
    else:
        prefix: list[dict] = []
        prefix_matching = 0
        sufficient = False
        next_month: str | None = None
        for key in candidates:
            if key not in months_meta:
                next_month = key
                break
            c = month_matches.get(key, 0)
            prefix.append({"month": key, "matching": c})
            prefix_matching += c
            if prefix_matching >= cap:
                sufficient = True
                break
        else:
            sufficient = prefix_matching >= cap
        start = candidates.index(next_month) if next_month else len(candidates)
        remaining = candidates[start:]
        remaining_raw = [k for k in remaining if k in raw_only]
        remaining_dl = [k for k in remaining if k not in months_meta and k not in raw_only]
        result.update({
            "mode": "cap",
            "cached_reads": prefix,
            "prefix": prefix,
            "prefix_matching": prefix_matching,
            "sufficient_from_cache": sufficient,
            "next_month": next_month,
            "next_source": month_source(next_month) if next_month else None,
            "remaining_months": len(remaining),
            "to_process": remaining,
            "to_process_from_raw_cache": remaining_raw,
            "to_download": remaining_dl,
            "will_read_all_range": False,
            "available_matching_in_range": None if remaining else cached_matches_in_range,
            "current_month_refresh": bool(
                next_month == now_key and _current_month_stale(now_key, rdir / f"{now_key}.json", now_key, now)
            ),
        })
    return result
