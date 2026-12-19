from datetime import datetime, timezone
from types import SimpleNamespace
import pytest

from app.core.timeparse import resolve_and_validate


def _cfg():
    return SimpleNamespace(
        TIMEZONE="Asia/Kolkata",
        WORKING_HOURS="09:00-19:00",
        DEFAULT_DURATION_MIN=30,
        MAX_DURATION_MIN=120,
        MAX_ADVANCE_DAYS=7,
    )


# Reference: 2026-12-21T11:15:00+05:30 == 2026-12-21T05:45:00Z
NOW_UTC = datetime(2026, 12, 21, 5, 45, 0, tzinfo=timezone.utc)


def test_valid_booking_with_offset():
    s, e, warnings = resolve_and_validate("2026-12-21T14:45:00+05:30", 60, NOW_UTC, _cfg())
    assert s == datetime(2026, 12, 21, 9, 15, 0, tzinfo=timezone.utc)
    assert e == datetime(2026, 12, 21, 10, 15, 0, tzinfo=timezone.utc)
    assert warnings == []


def test_naive_iso_assumes_configured_timezone():
    s, e, warnings = resolve_and_validate("2026-12-21T15:00:00", None, NOW_UTC, _cfg())
    assert s == datetime(2026, 12, 21, 9, 30, 0, tzinfo=timezone.utc)
    assert e == datetime(2026, 12, 21, 10, 0, 0, tzinfo=timezone.utc)
    assert "defaulted_duration_30m" in warnings


def test_abhi_2_min_grace_clamps_to_now():
    s, e, _ = resolve_and_validate("2026-12-21T11:13:30+05:30", 30, NOW_UTC, _cfg())
    assert s == NOW_UTC
    assert e == datetime(2026, 12, 21, 6, 15, 0, tzinfo=timezone.utc)


def test_past_time_rejected():
    with pytest.raises(ValueError, match="IN_THE_PAST"):
        resolve_and_validate("2026-12-21T10:00:00+05:30", 30, NOW_UTC, _cfg())


def test_missing_start_time():
    with pytest.raises(ValueError, match="MISSING_START_TIME"):
        resolve_and_validate(None, 30, NOW_UTC, _cfg())


def test_duration_too_short():
    with pytest.raises(ValueError, match="DURATION_TOO_SHORT"):
        resolve_and_validate("2026-12-21T12:00:00+05:30", 5, NOW_UTC, _cfg())


def test_duration_too_long():
    with pytest.raises(ValueError, match="DURATION_TOO_LONG"):
        resolve_and_validate("2026-12-21T12:00:00+05:30", 150, NOW_UTC, _cfg())


def test_outside_working_hours_late():
    with pytest.raises(ValueError, match="OUTSIDE_WORKING_HOURS"):
        resolve_and_validate("2026-12-22T18:30:00+05:30", 60, NOW_UTC, _cfg())


def test_outside_working_hours_early():
    with pytest.raises(ValueError, match="OUTSIDE_WORKING_HOURS"):
        resolve_and_validate("2026-12-22T08:30:00+05:30", 30, NOW_UTC, _cfg())


def test_beyond_advance_window():
    with pytest.raises(ValueError, match="BEYOND_ADVANCE_WINDOW"):
        resolve_and_validate("2027-01-05T14:00:00+05:30", 30, NOW_UTC, _cfg())


def test_exact_7_days_advance_allowed():
    s, e, _ = resolve_and_validate("2026-12-28T10:00:00+05:30", 30, NOW_UTC, _cfg())
    assert s == datetime(2026, 12, 28, 4, 30, 0, tzinfo=timezone.utc)
    assert e == datetime(2026, 12, 28, 5, 0, 0, tzinfo=timezone.utc)
