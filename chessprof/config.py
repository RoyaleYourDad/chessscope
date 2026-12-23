"""Paths, presets and Stockfish engine management."""
from __future__ import annotations

import pathlib
import shutil
import tempfile
import urllib.request
import zipfile

VERSION = "1.1.0"

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
GAMES_DIR = DATA_DIR / "games"
ANALYSIS_DIR = DATA_DIR / "analysis"
JOBS_DIR = DATA_DIR / "jobs"
CUSTOM_DIR = DATA_DIR / "custom"
PROFILE_DIR = DATA_DIR / "profiles"
REPORTS_DIR = ROOT / "reports"
ENGINE_DIR = ROOT / "engine"
WEB_DIR = ROOT / "web"

ENGINE_URL = (
    "https://github.com/official-stockfish/Stockfish/releases/download/"
    "sf_19/stockfish-windows-x86-64-universal.zip"
)
ENGINE_UA = "ChessScope/1.0 (local chess analysis; python-chess)"

# Analysis presets. Pass 1 runs at base_depth for every position; pass 2
# re-analyses suspicious / decisive positions at critical_depth with more lines.
PRESETS: dict[str, dict] = {
    "quick": {
        "label": "Fast",
        "base_depth": 8,
        "critical_depth": 8,
        "base_multipv": 2,
        "critical_multipv": 2,
        "crit_threshold": 4.0,
        "hash_mb": 32,
        "single_pass": True,
        "desc": "Chess.com-style single pass, depth 8. Fastest first look.",
    },
    "standard": {
        "label": "Review (default)",
        "base_depth": 12,
        "critical_depth": 12,
        "base_multipv": 2,
        "critical_multipv": 2,
        "crit_threshold": 3.5,
        "hash_mb": 64,
        "single_pass": True,
        "desc": "Chess.com-style Game Review: ONE Stockfish pass per position, cached forever.",
    },
    "deep": {
        "label": "Deep",
        "base_depth": 16,
        "critical_depth": 16,
        "base_multipv": 2,
        "critical_multipv": 2,
        "crit_threshold": 3.0,
        "hash_mb": 96,
        "single_pass": True,
        "desc": "Single pass at depth 16. Stronger, still no second re-check pass.",
    },
    "extreme": {
        "label": "Maximum",
        "base_depth": 20,
        "critical_depth": 20,
        "base_multipv": 2,
        "critical_multipv": 2,
        "crit_threshold": 2.5,
        "hash_mb": 128,
        "single_pass": True,
        "desc": "Single pass at depth 20. Slow; for small selections only.",
    },
}


def ensure_dirs() -> None:
    for d in (RAW_DIR, GAMES_DIR, ANALYSIS_DIR, JOBS_DIR, CUSTOM_DIR, PROFILE_DIR, REPORTS_DIR, ENGINE_DIR):
        d.mkdir(parents=True, exist_ok=True)


def find_engine() -> pathlib.Path | None:
    """Locate a Stockfish executable inside ./engine."""
    candidates = [c for c in ENGINE_DIR.rglob("*.exe") if "stockfish" in c.name.lower() or "sf" in c.name.lower()]
    if not candidates:
        return None
    # Prefer our managed Stockfish 19 build (fastest verified build on this machine).
    sf19 = [c for c in candidates if "sf19" in str(c).lower()]
    if sf19:
        sf19.sort(key=lambda p: p.stat().st_size, reverse=True)
        return sf19[0]
    candidates.sort(key=lambda p: p.stat().st_size, reverse=True)
    return candidates[0]


def ensure_engine(progress=None) -> pathlib.Path:
    """Return path to Stockfish, downloading the official build if necessary."""
    exe = find_engine()
    if exe and exe.exists():
        return exe
    ensure_dirs()
    if progress:
        progress("engine", "Downloading Stockfish 19 (official build)...")
    ENGINE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="sfdownload_", dir=str(ENGINE_DIR)))
    try:
        zip_path = tmp / "stockfish.zip"
        req = urllib.request.Request(ENGINE_URL, headers={"User-Agent": ENGINE_UA})
        with urllib.request.urlopen(req, timeout=180) as resp, open(zip_path, "wb") as fh:
            shutil.copyfileobj(resp, fh)
        extract = tmp / "extracted"
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(extract)
        exe = next(extract.rglob("*.exe"))
        dest_dir = ENGINE_DIR / "sf19"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / exe.name
        shutil.copy2(exe, dest)
        return dest
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
