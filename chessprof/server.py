"""Local web application + JSON API for ChessScope (stdlib only)."""
from __future__ import annotations

import json
import mimetypes
import os
import re
import threading
import time
import traceback
import uuid
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import config, custom, fetch, filters, profile as profile_mod, report as report_mod, clone, live
from .analysis import AnalysisCancelled, analysis_dir, analyze_game, load_all_analyses, load_analysis, run_analysis

import chess
import chess.engine

USER_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")

_jobs_lock = threading.Lock()
_jobs: dict[str, dict] = {}
_cancel_jobs: set[str] = set()


class _JobCancelled(Exception):
    pass


def _cancel_requested(job_id: str) -> bool:
    with _jobs_lock:
        return job_id in _cancel_jobs
_profile_cache: dict[str, tuple] = {}
_preview_cache: dict[str, tuple] = {}
_cache_lock = threading.Lock()
_active_job: str | None = None


def _bool_param(v) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "on")
    return bool(v)


def _selection_from_body(body: dict) -> tuple[dict, int | None]:
    """Validate the game-selection fields shared by /api/analyze and /api/fetch/preview."""
    raw_max = body.get("max_games")
    max_games: int | None = None
    if raw_max not in (None, ""):
        if isinstance(raw_max, bool):
            raise ValueError("Max games must be a positive whole number.")
        try:
            max_games = int(raw_max)
        except (TypeError, ValueError):
            raise ValueError("Max games must be a positive whole number.")
        if max_games < 1:
            raise ValueError("Max games must be at least 1.")
        if max_games > 100000:
            raise ValueError("Max games is too large (limit 100,000).")
    for key, label in (("since", "start date"), ("until", "end date")):
        val = body.get(key)
        if val not in (None, "") and filters.parse_date(val) is None:
            raise ValueError(f"Invalid {label}: {val!r}. Use YYYY-MM-DD or an ISO timestamp.")
    since = filters.parse_date(body.get("since"), end_of_day=False)
    until = filters.parse_date(body.get("until"), end_of_day=True)
    if since is not None and until is not None and since > until:
        raise ValueError("The start date must be before the end date.")
    raw_tcs = body.get("time_classes")
    if isinstance(raw_tcs, str):
        raw_tcs = [t.strip() for t in raw_tcs.split(",") if t.strip()]
    tcs: list[str] = []
    for t in (raw_tcs or []):
        name = str(t).strip().lower()
        if not name or name == "all":
            continue
        if name not in ("bullet", "blitz", "rapid", "daily"):
            raise ValueError(f"Unknown time class '{t}'. Use bullet, blitz, rapid or daily.")
        tcs.append(name)
    flt = filters.normalize_filters(
        since=since, until=until, time_classes=tcs, color=body.get("color"),
        rated_only=_bool_param(body.get("rated_only")),
    )
    return flt, max_games


# ----------------------------------------------------------------------------
# Jobs
# ----------------------------------------------------------------------------
def _job_path(job_id: str) -> Path:
    return config.JOBS_DIR / f"{job_id}.json"


def _save_job(job: dict) -> None:
    # One-off PGN jobs are ephemeral and live in memory only; never write them
    # into the normal profile job history.
    if job.get("kind") == "custom":
        return
    try:
        config.JOBS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _job_path(job["job_id"]).with_suffix(".tmp")
        tmp.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_job_path(job["job_id"]))
    except Exception:
        pass


def _log(job: dict, message: str, level: str = "info") -> None:
    job.setdefault("logs", []).append({
        "t": int(time.time()), "level": level, "message": str(message)[:400],
    })
    if len(job["logs"]) > 120:
        job["logs"] = job["logs"][-120:]


def load_jobs() -> None:
    config.ensure_dirs()
    for p in config.JOBS_DIR.glob("*.json"):
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(j, dict) and j.get("job_id"):
                if j.get("status") == "running":
                    j["status"] = "failed"
                    j["error"] = "Server restarted while the job was running"
                    j["phase"] = "failed"
                    _save_job(j)
                _jobs[j["job_id"]] = j
        except Exception:
            continue


def _run_job(job_id: str, username: str, preset: str, flt: dict, refresh: bool, workers: int | None, max_games: int | None) -> None:
    global _active_job
    job = _jobs[job_id]

    def set_job(**kw):
        job.update(kw)
        job["updated_at"] = int(time.time())
        _save_job(job)

    def on_fetch(stage, msg, **kw):
        _log(job, msg)
        set_job(phase="fetching", message=msg)

    def on_analysis(stage, msg, **kw):
        _log(job, msg)
        prog = job.setdefault("progress", {})
        for k in ("done", "total", "failed", "elapsed", "eta_seconds", "game_id", "last_rate", "analyzed_now", "pending_total", "already", "finished"):
            if k in kw and kw[k] is not None:
                prog[k] = kw[k]
        set_job(phase="analyzing", message=msg, progress=prog)

    try:
        set_job(status="running", phase="fetching", message=f"Loading games for {username}...", started_at=int(time.time()))
        if _cancel_requested(job_id):
            raise _JobCancelled()
        data = fetch.fetch_user_games(
            username, progress=on_fetch, refresh=False,
            since=flt.get("since"), until=flt.get("until"),
            time_classes=flt.get("time_classes"), color=flt.get("color"),
            rated_only=bool(flt.get("rated_only")), max_games=max_games,
        )
        if _cancel_requested(job_id):
            raise _JobCancelled()
        with _cache_lock:
            _preview_cache.clear()
        # The fetch returns exactly the selected games (filters + newest max_games applied).
        finfo = data.get("fetch") or {}
        records = data["records"]
        records.sort(key=lambda r: r.get("end_time") or 0)
        job["progress"] = {"done": 0, "total": len(records), "failed": 0, "elapsed": 0.0, "eta_seconds": None}
        if not records:
            if finfo.get("stop_reason") == "no_archives":
                raise RuntimeError("No monthly archives fall inside the selected date range.")
            if finfo.get("months_skipped") and not finfo.get("months_examined"):
                raise RuntimeError("Could not download the needed monthly archives from Chess.com. Check your connection and try again.")
            raise RuntimeError("No games matched the selected filters.")
        preset_info = config.PRESETS[preset]
        examined = len(finfo.get("months_examined") or [])
        downloaded = len(finfo.get("months_downloaded") or [])
        _log(job, f"Fetched {examined} monthly archive(s) ({downloaded} downloaded, "
                  f"{finfo.get('cached_months', '?')}/{finfo.get('archives_total', '?')} cached locally); "
                  f"{finfo.get('matched_before_cap', len(records))} matching, {len(records)} selected "
                  f"({filters.filter_label(flt)}{f', newest {max_games}' if max_games else ''}); "
                  f"preset {preset}: base d{preset_info['base_depth']} -> critical d{preset_info['critical_depth']}")
        set_job(phase="analyzing", message=f"Starting analysis of {len(records)} games...", preset=preset, fetch=finfo)
        result = run_analysis(username, records, preset, workers=workers, refresh=refresh, progress=on_analysis, should_stop=lambda: _cancel_requested(job_id))
        if result["failed"]:
            _log(job, f"{len(result['failed'])} games failed to analyze", "warn")
        if result.get("cancelled") or _cancel_requested(job_id):
            _log(job, f"Analysis cancelled: {result['analyzed']} games analyzed and saved", "warn")
            set_job(
                status="cancelled", phase="cancelled", finished_at=int(time.time()),
                message=f"Analysis cancelled. {result['analyzed']} games were analyzed and saved.",
            )
            return
        set_job(phase="profiling", message="Building your deep profile and report...")
        prof = compute_profile_cached(username, flt, include_comparison=True)
        rep_errors = _write_reports(username, prof)
        if rep_errors:
            _log(job, "Report files could not be written: " + "; ".join(rep_errors), "warn")
        else:
            _log(job, "Profile and report generated.")
        set_job(
            status="completed", phase="completed", finished_at=int(time.time()),
            message=f"Done: {result['analyzed']} games analyzed, {result['skipped']} cached, {len(result['failed'])} failed.",
            failed_games=[{"id": f["id"], "error": f["error"]} for f in result["failed"]][:20],
            profile_summary={
                "skill_index": prof["overview"]["skill_index"], "grade": prof["overview"]["grade"],
                "archetype": prof["overview"]["archetype"], "accuracy": prof["overview"]["accuracy"],
            },
        )
    except _JobCancelled:
        _log(job, "Analysis cancelled", "warn")
        prog = job.setdefault("progress", {})
        done_now = prog.get("analyzed_now", 0)
        set_job(
            status="cancelled", phase="cancelled", finished_at=int(time.time()),
            message=f"Analysis cancelled. {done_now} games were analyzed and saved.",
        )
    except Exception as e:
        _log(job, f"Job failed: {e}", "error")
        set_job(status="failed", phase="failed", error=str(e), message=str(e), trace=traceback.format_exc(limit=6), finished_at=int(time.time()))
    finally:
        with _jobs_lock:
            _cancel_jobs.discard(job_id)
            _active_job = None


def _run_custom_job(job_id: str, pgn_text: str, user_color: str, preset: str, token: str) -> None:
    """Analyse a single one-off PGN in memory, saving only the final result under data/custom."""
    global _active_job
    job = _jobs[job_id]
    engine = None
    counts = {"pass1": 0, "pass2": 0, "p1_total": 0, "p2_total": 0}

    def set_job(**kw):
        job.update(kw)
        job["updated_at"] = int(time.time())

    def on_progress(stage: str, done: int, total: int, **extra) -> None:
        plies = int(extra.get("plies") or 0)
        if stage == "pass1":
            counts["p1_total"] = total
            counts["pass1"] = done
            pct = 68.0 * (done / max(1, total))
            msg = f"Pass 1: evaluating position {done}/{total} at base depth"
        elif stage == "pass2":
            counts["p2_total"] = total
            counts["pass2"] = done
            pct = (68.0 + 29.0 * (done / total)) if total else 97.0
            msg = (f"Pass 2: deep re-check {done}/{total} critical positions"
                   if total else "Pass 2: no critical positions to re-check")
        else:
            pct = 97.5
            msg = "Building move labels, motifs and game summary..."
        prog = {
            "stage": stage, "done": done, "total": total, "pct": round(pct, 1),
            "pass1_done": counts["pass1"], "pass1_total": counts["p1_total"],
            "pass2_done": counts["pass2"], "pass2_total": counts["p2_total"],
            "elapsed": round(time.time() - job.get("started_at", time.time()), 1),
            "plies": plies,
        }
        set_job(phase="analyzing", message=msg, progress=prog)

    try:
        set_job(
            status="running", phase="analyzing", started_at=int(time.time()),
            message="Preparing Stockfish...",
            progress={"stage": "starting", "pct": 0.0, "elapsed": 0.0},
        )
        if _cancel_requested(job_id):
            raise AnalysisCancelled()
        game, _parsed = custom.build_custom_game(pgn_text, user_color, game_id=token)
        engine_path = config.ensure_engine()
        engine = chess.engine.SimpleEngine.popen_uci(str(engine_path))
        try:
            engine.configure({"Threads": 1, "Hash": max(32, int(config.PRESETS[preset].get("hash_mb") or 64))})
        except Exception:
            pass
        preset_info = config.PRESETS[preset]
        _log(job, f"Analysing {game['white']['username']} vs {game['black']['username']} "
                  f"({len(game['moves'])} plies) from {'White' if user_color == 'white' else 'Black'}'s side; "
                  f"preset {preset}: d{preset_info['base_depth']} -> d{preset_info['critical_depth']}")
        analysis = analyze_game(
            engine, game, preset, progress=on_progress,
            should_stop=lambda: _cancel_requested(job_id),
        )
        if _cancel_requested(job_id):
            raise AnalysisCancelled()
        # Pre-render the first engine line as SAN for the game viewer.
        for pos in analysis.get("positions") or []:
            lines = pos.get("lines") or []
            if lines and isinstance(lines[0], dict):
                try:
                    lines[0]["pv_san"] = profile_mod._pv_san(pos.get("fen") or "", lines[0].get("pv") or [], 8)
                except Exception:
                    lines[0]["pv_san"] = []
        custom.save_custom_result(token, game, analysis)
        elapsed = round(time.time() - job.get("started_at", time.time()), 1)
        total_positions = len(game["moves"]) + 1
        _log(job, f"One-off PGN analysis complete in {elapsed:.1f}s ({len(game['moves'])} plies).")
        set_job(
            status="completed", phase="completed", finished_at=int(time.time()), token=token,
            message=f"Done: analysed {len(game['moves'])} plies in {elapsed:.1f}s.",
            progress={"stage": "done", "pct": 100.0, "elapsed": elapsed, "done": total_positions, "total": total_positions},
        )
    except AnalysisCancelled:
        _log(job, "Analysis cancelled", "warn")
        set_job(status="cancelled", phase="cancelled", finished_at=int(time.time()),
                message="PGN analysis cancelled — nothing was saved.")
    except custom.PgnError as e:
        _log(job, f"PGN error: {e}", "error")
        set_job(status="failed", phase="failed", error=str(e), message=str(e), finished_at=int(time.time()))
    except Exception as e:
        _log(job, f"Job failed: {e}", "error")
        set_job(status="failed", phase="failed", error=str(e), message=str(e),
                trace=traceback.format_exc(limit=6), finished_at=int(time.time()))
    finally:
        try:
            if engine is not None:
                engine.quit()
        except Exception:
            pass
        with _jobs_lock:
            _cancel_jobs.discard(job_id)
            if _active_job == job_id:
                _active_job = None


def _write_reports(username: str, prof: dict) -> list[str]:
    """Write the profile JSON and markdown report next to each other. Returns error strings (if any)."""
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    slug = fetch._slug(username)
    errors: list[str] = []
    try:
        (config.REPORTS_DIR / f"{slug}_profile.json").write_text(json.dumps(prof, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:
        errors.append(f"profile JSON: {e}")
    try:
        (config.REPORTS_DIR / f"{slug}_report.md").write_text(report_mod.generate_report(prof), encoding="utf-8")
    except Exception as e:
        errors.append(f"markdown report: {type(e).__name__}: {e}")
    return errors


def compute_profile_cached(username: str, flt: dict, include_comparison: bool = True) -> dict:
    idx = fetch.load_index(username)
    if not idx:
        raise FileNotFoundError(f"No cached games for '{username}'")
    key = json.dumps({"u": username.lower(), "f": flt, "c": include_comparison}, sort_keys=True)
    adir = analysis_dir(username)
    stamps = []
    if adir.exists():
        for p in adir.glob("*.json"):
            try:
                st = p.stat()
                stamps.append((p.name, st.st_mtime_ns, st.st_size))
            except Exception:
                continue
    stamp = (len(stamps), max((s[1] for s in stamps), default=0), sum(s[2] for s in stamps), idx.get("updated_at"))
    with _cache_lock:
        hit = _profile_cache.get(key)
        if hit and hit[0] == stamp:
            return hit[1]
    prof = profile_mod.build_profile(username, idx, flt, include_comparison=include_comparison)
    with _cache_lock:
        if len(_profile_cache) > 24:
            _profile_cache.clear()
        _profile_cache[key] = (stamp, prof)
    return prof


# Opponent cloning lives in chessprof/clone.py (behavioral policy, not Elo limits).


# ----------------------------------------------------------------------------
# HTTP handler
# ----------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "ChessScope/1.0"

    def log_message(self, fmt, *args):  # quieter console
        if "/api/" in (args[0] if args else ""):
            return
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {fmt % args}")

    # ---- helpers ----
    def _send(self, code: int, body: bytes, content_type: str = "application/json; charset=utf-8", extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _err(self, code: int, message: str):
        self._json({"error": message}, code)

    def _query(self) -> dict:
        q = parse_qs(urlparse(self.path).query, keep_blank_values=False)
        return {k: v[-1] for k, v in q.items() if v}

    def _flt_from_query(self, q: dict) -> dict:
        tcs = [x for x in (q.get("time_classes") or "").split(",") if x.strip()]
        if q.get("time_class"):
            tcs.append(q["time_class"])
        return filters.normalize_filters(
            since=q.get("since"), until=q.get("until"), time_classes=tcs,
            color=q.get("color"), rated_only=str(q.get("rated_only", "")).lower() in ("1", "true", "yes"),
        )

    def _flt_key(self, flt: dict) -> tuple:
        return (flt.get("since"), flt.get("until"), tuple(flt.get("time_classes") or []), flt.get("color"), flt.get("rated_only"))

    def _serve_static(self, rel: str):
        web = config.WEB_DIR.resolve()
        target = (web / rel).resolve()
        if not str(target).startswith(str(web)) or not target.is_file():
            self._err(404, "Not found")
            return
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)

    # ---- routing ----
    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        q = self._query()
        try:
            if path in ("/", "/index.html"):
                return self._serve_static("index.html")
            if path in ("/styles.css", "/app.js", "/boardfx.css", "/boardfx.js", "/favicon.svg", "/logo.svg") or (path.startswith("/pieces/") and path.endswith(".svg") and ".." not in path):
                return self._serve_static(path.lstrip("/"))
            if path == "/api/health":
                exe = config.find_engine()
                return self._json({"ok": True, "version": config.VERSION, "engine": exe.name if exe else None, "presets": config.PRESETS})
            if path == "/api/play/model":
                uname = q.get("username") or ""
                if not USER_RE.match(uname):
                    return self._err(400, "Invalid username")
                try:
                    m = clone.get_model(uname)
                except FileNotFoundError as e:
                    return self._err(404, str(e))
                except Exception as e:
                    return self._err(500, f"Clone model failed: {e}")
                return self._json({"username": uname, "model": clone.public_model(m),
                                   "controls": m["controls"],
                                   "defaults": {"human_color": "w", "time_control": m["default_control"], "mode": "clone"}})
            if path == "/api/play/state":
                s = clone.load_session(q.get("session_id") or "")
                if not s:
                    return self._err(404, "Session not found")
                return self._json({"session": clone.session_view(s)})
            if path == "/api/users":
                users = []
                if config.GAMES_DIR.exists():
                    for d in sorted(config.GAMES_DIR.iterdir()):
                        idxp = d / "index.json"
                        if idxp.exists():
                            try:
                                idx = json.loads(idxp.read_text(encoding="utf-8"))
                                adir = analysis_dir(idx.get("username", d.name))
                                analyzed = len(list(adir.glob("*.json"))) if adir.exists() else 0
                                cov = fetch.archive_coverage(idx)
                                users.append({
                                    "username": idx.get("username", d.name), "games": len(idx.get("games", [])),
                                    "analyzed": analyzed, "updated_at": idx.get("updated_at"),
                                    "cached_months": cov["cached_months"], "archives": cov["archives"], "partial": cov["partial"],
                                })
                            except Exception:
                                continue
                return self._json({"users": users})
            if path == "/api/jobs":
                uname = (q.get("username") or "").lower()
                with _jobs_lock:
                    js = [j for j in _jobs.values()
                          if j.get("kind") != "custom" and (not uname or j.get("username", "").lower() == uname)]
                js.sort(key=lambda j: j.get("created_at", 0), reverse=True)
                return self._json({"jobs": js[:10], "active": _active_job})
            m = re.match(r"^/api/jobs/([A-Za-z0-9-]+)$", path)
            if m:
                j = _jobs.get(m.group(1))
                if not j:
                    return self._err(404, "Job not found")
                return self._json(j)
            m = re.match(r"^/api/custom/([a-f0-9]{8,32})$", path)
            if m:
                token = m.group(1)
                payload = custom.load_custom_result(token)
                if not payload:
                    return self._err(404, "One-off PGN result not found or expired. Run the analysis again.")
                rec = payload["game"]
                a = payload["analysis"]
                meta = {k: rec.get(k) for k in (
                    "id", "url", "date", "end_time", "time_class", "time_control", "base_seconds", "increment_seconds",
                    "rated", "result", "user_color", "user_result", "user_rating", "opp_rating", "opp_username",
                    "white", "black", "eco", "eco_url", "opening", "opening_family", "opening_variation",
                    "termination", "termination_reason", "ply_count", "final_fen",
                )}
                meta["moves"] = rec.get("moves", [])
                meta["custom"] = True
                return self._json({"game": meta, "analysis": a, "custom": True, "token": token})
            m = re.match(r"^/api/profile/([^/]+)/report$", path)
            if m:
                uname = m.group(1)
                if not USER_RE.match(uname):
                    return self._err(400, "Invalid username")
                flt = self._flt_from_query(q)
                try:
                    prof = compute_profile_cached(uname, flt, include_comparison=str(q.get("compare", "1")) not in ("0", "false"))
                except FileNotFoundError as e:
                    return self._err(404, str(e))
                md = report_mod.generate_report(prof)
                if q.get("format") == "json":
                    return self._json({"markdown": md})
                self._send(200, md.encode("utf-8"), "text/markdown; charset=utf-8")
                return
            m = re.match(r"^/api/profile/([^/]+)$", path)
            if m:
                uname = m.group(1)
                if not USER_RE.match(uname):
                    return self._err(400, "Invalid username")
                flt = self._flt_from_query(q)
                try:
                    prof = compute_profile_cached(uname, flt, include_comparison=str(q.get("compare", "1")) not in ("0", "false"))
                except FileNotFoundError as e:
                    return self._err(404, str(e))
                return self._json(prof)
            m = re.match(r"^/api/games/([^/]+)$", path)
            if m:
                uname = m.group(1)
                if not USER_RE.match(uname):
                    return self._err(400, "Invalid username")
                idx = fetch.load_index(uname)
                if not idx:
                    return self._err(404, "No cached games")
                flt = self._flt_from_query(q)
                selected = filters.filter_games(idx.get("games", []), flt)
                analyses = load_all_analyses(uname)
                raw_rows = profile_mod.build_game_rows(selected, analyses)
                rows = []
                for r in raw_rows:
                    rows.append({k: r.get(k) for k in (
                        "id", "url", "end_time", "date", "time_class", "time_control", "user_color", "user_result",
                        "user_rating", "opp_rating", "opp_username", "opp_diff", "eco", "opening", "opening_family",
                        "ply_count", "termination_reason", "analyzed", "accuracy_user", "accuracy_opp", "acpl_user",
                        "labels_user", "labels_opp", "w_err_user", "opening_acc", "endgame_acc", "phase_accuracy_user", "phase_accuracy_opp", "est_rating_user", "est_rating_opp", "max_wp", "min_wp",
                        "blown_win", "comeback", "first_user_moves", "user_moves", "opening_user_moves",
                    )})
                return self._json({"username": uname, "games": rows, "count": len(rows), "flt": flt})
            m = re.match(r"^/api/game/([^/]+)/([^/]+)$", path)
            if m:
                uname, gid = m.group(1), m.group(2)
                if not USER_RE.match(uname) or not ID_RE.match(gid):
                    return self._err(400, "Invalid request")
                rec = fetch.load_game_record(uname, gid)
                if not rec:
                    return self._err(404, "Game not found")
                a = load_analysis(uname, gid)
                if a:
                    # Add SAN renderings of the principal variation for the game viewer.
                    for pos in a.get("positions") or []:
                        lines = pos.get("lines") or []
                        if lines and isinstance(lines[0], dict) and "pv_san" not in lines[0]:
                            try:
                                lines[0]["pv_san"] = profile_mod._pv_san(pos.get("fen") or "", lines[0].get("pv") or [], 8)
                            except Exception:
                                lines[0]["pv_san"] = []
                meta = {k: rec.get(k) for k in (
                    "id", "url", "date", "end_time", "time_class", "time_control", "base_seconds", "increment_seconds",
                    "rated", "result", "user_color", "user_result", "user_rating", "opp_rating", "opp_username",
                    "white", "black", "eco", "eco_url", "opening", "opening_family", "opening_variation",
                    "termination", "termination_reason", "ply_count", "final_fen",
                )}
                meta["moves"] = rec.get("moves", [])
                return self._json({"game": meta, "analysis": a})
            if path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            return self._err(404, "Not found")
        except FileNotFoundError as e:
            return self._err(404, str(e))
        except Exception as e:
            traceback.print_exc()
            return self._err(500, f"Server error: {e}")

    def do_POST(self):
        global _active_job
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > 4_000_000:
                return self._err(413, "Request too large")
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except Exception:
                return self._err(400, "Invalid JSON")
            m = re.match(r"^/api/jobs/([A-Za-z0-9-]+)/cancel$", path)
            if m:
                job_id = m.group(1)
                with _jobs_lock:
                    j = _jobs.get(job_id)
                    if not j:
                        return self._err(404, "Job not found")
                    if j.get("status") not in ("running", "queued"):
                        return self._json({"job": j})
                    _cancel_jobs.add(job_id)
                    j["message"] = "Cancelling..."
                    j["updated_at"] = int(time.time())
                    _save_job(j)
                return self._json({"job": j})
            if path == "/api/custom/inspect":
                pgn_text = body.get("pgn")
                if not isinstance(pgn_text, str):
                    return self._err(400, "Provide a PGN string.")
                try:
                    preview = custom.inspect_pgn(pgn_text)
                except custom.PgnError as e:
                    return self._err(400, str(e))
                return self._json({"preview": preview})
            if path == "/api/custom/analyze":
                pgn_text = body.get("pgn")
                if not isinstance(pgn_text, str) or not pgn_text.strip():
                    return self._err(400, "Paste a PGN or upload a .pgn file first.")
                preset = str(body.get("preset") or "standard").lower()
                if preset not in config.PRESETS:
                    return self._err(400, f"Unknown preset '{preset}'")
                user_color = str(body.get("user_color") or "white").lower()
                if user_color not in ("white", "black"):
                    return self._err(400, "Choose whether to analyse White or Black.")
                try:
                    game, _parsed = custom.build_custom_game(pgn_text, user_color)
                except custom.PgnError as e:
                    return self._err(400, str(e))
                token = str(game["id"]).removeprefix("pgn-")
                if not custom.CUSTOM_TOKEN_RE.match(token):
                    return self._err(500, "Could not allocate a result token.")
                display_name = game["white"]["username"] if user_color == "white" else game["black"]["username"]
                with _jobs_lock:
                    active = _jobs.get(_active_job, {}) if _active_job else {}
                    if active.get("status") in ("running", "queued"):
                        return self._json({"error": "Another analysis job is already running. Please wait for it to finish.", "active_job": _active_job}, 409)
                    job_id = "pgn-" + uuid.uuid4().hex[:10]
                    job = {
                        "job_id": job_id, "kind": "custom", "username": display_name,
                        "user_color": user_color, "preset": preset, "token": token,
                        "white": game["white"]["username"], "black": game["black"]["username"],
                        "result": game["result"],
                        "status": "queued", "phase": "queued", "message": "Queued...", "progress": {},
                        "created_at": int(time.time()), "updated_at": int(time.time()), "logs": [],
                    }
                    _jobs[job_id] = job
                    _active_job = job_id
                t = threading.Thread(
                    target=_run_custom_job, args=(job_id, pgn_text, user_color, preset, token),
                    daemon=True, name=f"custom-{job_id}",
                )
                t.start()
                return self._json({"job_id": job_id, "job": job, "token": token}, 202)
            if path == "/api/fetch/preview":
                username = str(body.get("username") or "").strip()
                if not USER_RE.match(username):
                    return self._err(400, "Enter a valid Chess.com username (letters, numbers, _ or -).")
                try:
                    flt, max_games = _selection_from_body(body)
                except ValueError as e:
                    return self._err(400, str(e))
                key = (username.lower(), json.dumps(flt, sort_keys=True), max_games)
                now = time.time()
                with _cache_lock:
                    hit = _preview_cache.get(key)
                if hit and now - hit[0] < 20:
                    return self._json(hit[1])
                try:
                    plan = fetch.preview_fetch(
                        username, since=flt.get("since"), until=flt.get("until"),
                        time_classes=flt.get("time_classes"), color=flt.get("color"),
                        rated_only=bool(flt.get("rated_only")), max_games=max_games,
                    )
                except (RuntimeError, ValueError) as e:
                    return self._err(400, str(e))
                with _cache_lock:
                    if len(_preview_cache) > 32:
                        _preview_cache.clear()
                    _preview_cache[key] = (now, plan)
                return self._json(plan)
            if path == "/api/analyze":
                username = str(body.get("username") or "").strip()
                if not USER_RE.match(username):
                    return self._err(400, "Enter a valid Chess.com username (letters, numbers, _ or -).")
                preset = str(body.get("preset") or "standard").lower()
                if preset not in config.PRESETS:
                    return self._err(400, f"Unknown preset '{preset}'")
                workers = body.get("workers")
                try:
                    workers = int(workers) if workers else None
                except Exception:
                    workers = None
                try:
                    flt, max_games = _selection_from_body(body)
                except ValueError as e:
                    return self._err(400, str(e))
                refresh = _bool_param(body.get("refresh"))
                with _jobs_lock:
                    active = _jobs.get(_active_job, {}) if _active_job else {}
                    if active.get("status") in ("running", "queued"):
                        return self._json({"error": "Another analysis job is already running. Please wait for it to finish.", "active_job": _active_job}, 409)
                    job_id = uuid.uuid4().hex[:12]
                    job = {
                        "job_id": job_id, "username": username, "preset": preset, "filters": flt,
                        "refresh": refresh, "workers": workers, "max_games": max_games,
                        "status": "queued", "phase": "queued", "message": "Queued...", "progress": {},
                        "created_at": int(time.time()), "updated_at": int(time.time()), "logs": [],
                    }
                    _jobs[job_id] = job
                    _active_job = job_id
                    _save_job(job)
                t = threading.Thread(
                    target=_run_job, args=(job_id, username, preset, flt, refresh, workers, max_games),
                    daemon=True, name=f"job-{job_id}",
                )
                t.start()
                return self._json({"job_id": job_id, "job": job}, 202)
            if path == "/api/play/new":
                uname = str(body.get("username") or "").strip()
                if not USER_RE.match(uname):
                    return self._err(400, "Invalid username")
                try:
                    model = clone.get_model(uname)
                    sess = clone.new_session(
                        uname, human_color=body.get("human_color") or "w",
                        time_control=body.get("time_control"), mode=body.get("mode") or "clone",
                        seed=body.get("seed"), clock=body.get("clock", True), model=model)
                    reply = clone.clone_reply(sess, model) if sess["turn"] != sess["human_color"] else None
                except FileNotFoundError as e:
                    return self._err(404, str(e))
                except Exception as e:
                    traceback.print_exc()
                    return self._err(500, f"Could not start clone game: {e}")
                return self._json({"session": clone.session_view(sess, model),
                                   "model": clone.public_model(model), "reply": reply}, 201)
            if path == "/api/play/move":
                sid = body.get("session_id")
                if sid:
                    sess = clone.load_session(str(sid))
                    if not sess:
                        return self._err(404, "Session not found")
                    if sess["status"] != "playing":
                        return self._json({"session": clone.session_view(sess), "reply": None})
                    try:
                        model = clone.get_model(sess["username"])
                        clone.play_human(sess, str(body.get("uci") or ""), model)
                        reply = clone.clone_reply(sess, model)
                    except ValueError as e:
                        return self._err(400, str(e))
                    except Exception as e:
                        traceback.print_exc()
                        return self._err(500, f"Clone move failed: {e}")
                    return self._json({"session": clone.session_view(sess, model), "reply": reply})
                # Stateless compatibility path (no clock, no session).
                uname = str(body.get("username") or "").strip()
                fen = str(body.get("fen") or "").strip()
                if not USER_RE.match(uname) or not fen:
                    return self._err(400, "Provide session_id, or username + fen")
                try:
                    board = chess.Board(fen)
                    model = clone.get_model(uname)
                    import random as _rnd
                    m, info = clone.choose_move(model, board, [], _rnd.Random(0), {}, None, "clone")
                    if m is None:
                        return self._err(400, "Game is over")
                    return self._json({"move": m.uci(), "source": (info.get("book") or {}).get("kind") or "policy",
                                       "label": info.get("label"), "why": info.get("why")})
                except Exception as e:
                    traceback.print_exc()
                    return self._err(500, f"Clone move failed: {e}")
            if path == "/api/play/calibrate":
                uname = str(body.get("username") or "").strip()
                if not USER_RE.match(uname):
                    return self._err(400, "Invalid username")
                try:
                    rep = clone.calibrate(uname, samples=int(body.get("samples") or 40))
                except Exception as e:
                    traceback.print_exc()
                    return self._err(500, f"Calibration failed: {e}")
                return self._json({"report": rep})
            if path == "/api/play/resign":
                sess = clone.load_session(str(body.get("session_id") or ""))
                if not sess:
                    return self._err(404, "Session not found")
                sess["status"] = "resigned"
                sess["winner"] = "b" if sess["human_color"] == "w" else "w"
                clone._save(sess)
                return self._json({"session": clone.session_view(sess)})
            if path == "/api/live/analyze":
                fen = body.get("fen")
                uci = body.get("uci")
                depth = body.get("depth", live.DEFAULT_DEPTH)
                prev_error = _bool_param(body.get("prev_error"))
                try:
                    result = live.analyze_move(
                        fen, uci,  # type: ignore[arg-type]
                        depth=depth if depth is not None else live.DEFAULT_DEPTH,
                        prev_error=prev_error,
                    )
                except ValueError as e:
                    return self._err(400, str(e))
                except (RuntimeError, FileNotFoundError) as e:
                    msg = str(e)
                    if not msg.startswith("Stockfish is not available"):
                        msg = f"Stockfish is not available: {msg}"
                    return self._err(503, msg)
                except Exception as e:
                    traceback.print_exc()
                    return self._err(500, f"Live analysis failed: {e}")
                return self._json(result)
            return self._err(404, "Not found")
        except Exception as e:
            traceback.print_exc()
            return self._err(500, f"Server error: {e}")


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    config.ensure_dirs()
    load_jobs()
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    url = f"http://{host}:{port}/"
    print(f"ChessScope server running at {url}")
    print("Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        httpd.server_close()
