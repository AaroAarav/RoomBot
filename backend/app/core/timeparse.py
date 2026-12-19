from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo


def resolve_and_validate(
    start_iso: str | None,
    duration_min: int | None,
    now_utc: datetime,
    cfg,
) -> tuple[datetime, datetime, list[str]]:
    """Returns (start_utc, end_utc, warnings) or raises ValueError(code)."""
    tz = ZoneInfo(cfg.TIMEZONE)
    now_local = now_utc.astimezone(tz)
    warnings: list[str] = []

    if not start_iso:
        raise ValueError("MISSING_START_TIME")

    dt = datetime.fromisoformat(start_iso)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    start_local = dt.astimezone(tz)

    # Allow 2-minute tolerance for "abhi se" latency
    if start_local < now_local - timedelta(minutes=2):
        raise ValueError("IN_THE_PAST")
    if start_local < now_local:
        start_local = now_local.replace(second=0, microsecond=0)

    dur = duration_min or cfg.DEFAULT_DURATION_MIN
    if duration_min is None:
        warnings.append(f"defaulted_duration_{dur}m")
    if dur < 15:
        raise ValueError("DURATION_TOO_SHORT")
    if dur > cfg.MAX_DURATION_MIN:
        raise ValueError("DURATION_TOO_LONG")

    end_local = start_local + timedelta(minutes=dur)

    # Working hours check (e.g. 09:00-19:00)
    wh_start = time.fromisoformat(cfg.WORKING_HOURS.split("-")[0])
    wh_end = time.fromisoformat(cfg.WORKING_HOURS.split("-")[1])
    if start_local.time() < wh_start or end_local.time() > wh_end or end_local.date() != start_local.date():
        raise ValueError("OUTSIDE_WORKING_HOURS")

    # Max advance window check
    if (start_local.date() - now_local.date()).days > cfg.MAX_ADVANCE_DAYS:
        raise ValueError("BEYOND_ADVANCE_WINDOW")

    return start_local.astimezone(ZoneInfo("UTC")), end_local.astimezone(ZoneInfo("UTC")), warnings


def format_local_time(dt_utc: datetime, tz_name: str = "Asia/Kolkata") -> str:
    """Format UTC datetime to concise local clock string like '11:15 AM'."""
    local_dt = dt_utc.astimezone(ZoneInfo(tz_name))
    hour = local_dt.hour % 12 or 12
    ampm = "AM" if local_dt.hour < 12 else "PM"
    return f"{hour}:{local_dt.minute:02d} {ampm}"


def working_hours_bounds_utc(dt_utc: datetime, cfg) -> tuple[datetime, datetime]:
    """Return (wh_start_utc, wh_end_utc) for the local date of dt_utc."""
    tz = ZoneInfo(cfg.TIMEZONE)
    local_date = dt_utc.astimezone(tz).date()
    wh_start_t = time.fromisoformat(cfg.WORKING_HOURS.split("-")[0])
    wh_end_t = time.fromisoformat(cfg.WORKING_HOURS.split("-")[1])
    start_local = datetime.combine(local_date, wh_start_t, tzinfo=tz)
    end_local = datetime.combine(local_date, wh_end_t, tzinfo=tz)
    return start_local.astimezone(ZoneInfo("UTC")), end_local.astimezone(ZoneInfo("UTC"))
