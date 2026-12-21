"""Game selection filters shared by CLI, API and profile builder."""
from __future__ import annotations

from datetime import datetime, time, timezone


def parse_date(value, end_of_day: bool = False) -> int | None:
    """Parse 'YYYY-MM-DD', ISO datetime, epoch seconds or datetime -> epoch seconds."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    s = str(value).strip()
    if s.isdigit():
        return int(s)
    try:
        if len(s) == 10:
            d = datetime.strptime(s, "%Y-%m-%d").date()
            dt = datetime.combine(d, time(23, 59, 59) if end_of_day else time(0, 0, 0), tzinfo=timezone.utc)
            return int(dt.timestamp())
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except Exception:
        return None


def normalize_filters(
    since=None, until=None, time_classes=None, color=None, rated_only: bool = False,
) -> dict:
    if isinstance(time_classes, str):
        time_classes = [time_classes]
    tcs = sorted({str(t).strip().lower() for t in (time_classes or []) if str(t).strip() and str(t).strip().lower() != "all"})
    col = (color or "all").lower()
    if col not in ("white", "black"):
        col = "all"
    return {
        "since": parse_date(since, end_of_day=False),
        "until": parse_date(until, end_of_day=True),
        "time_classes": tcs or [],
        "color": col,
        "rated_only": bool(rated_only),
    }


def filter_games(games: list[dict], flt: dict) -> list[dict]:
    """Filter game/summary dicts. `until` is inclusive."""
    since = flt.get("since")
    until = flt.get("until")
    tcs = set(flt.get("time_classes") or [])
    color = flt.get("color") or "all"
    rated_only = bool(flt.get("rated_only"))
    out = []
    for g in games:
        et = g.get("end_time") or 0
        if since is not None and et < since:
            continue
        if until is not None and et > until:
            continue
        if tcs and (g.get("time_class") or "").lower() not in tcs:
            continue
        if color != "all" and g.get("user_color") != color:
            continue
        if rated_only and not g.get("rated", True):
            continue
        out.append(g)
    return out


def filter_label(flt: dict) -> str:
    from datetime import datetime, timezone
    parts = []
    if flt.get("since"):
        parts.append("from " + datetime.fromtimestamp(flt["since"], tz=timezone.utc).strftime("%Y-%m-%d"))
    if flt.get("until"):
        parts.append("to " + datetime.fromtimestamp(flt["until"], tz=timezone.utc).strftime("%Y-%m-%d"))
    if flt.get("time_classes"):
        parts.append("/".join(flt["time_classes"]))
    if flt.get("color") and flt["color"] != "all":
        parts.append(flt["color"])
    if flt.get("rated_only"):
        parts.append("rated only")
    return " ".join(parts) if parts else "all games"
