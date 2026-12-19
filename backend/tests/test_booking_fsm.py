from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import pytest

from app.core.booking_fsm import cancel_booking, checkin_booking, confirm_booking, end_booking_early
from app.db import Database
from app.providers.calendar import LocalCalendarAdapter
from app.scheduler import scheduler_tick
from scripts.seed import seed_database


def _cfg(scale: float = 1.0):
    return SimpleNamespace(
        TIMEZONE="Asia/Kolkata",
        WORKING_HOURS="09:00-19:00",
        DEFAULT_DURATION_MIN=30,
        MAX_DURATION_MIN=120,
        MAX_ADVANCE_DAYS=7,
        CHECKIN_GRACE_MIN=10,
        PROPOSAL_TTL_SEC=60,
        DEMO_TIME_SCALE=scale,
        LOG_RETENTION_DAYS=7,
    )


def _setup():
    db = Database(":memory:")
    seed_database(db)
    cal = LocalCalendarAdapter(db)
    return db, cal


@pytest.mark.asyncio
async def test_valid_lifecycle_and_early_end():
    db, cal = _setup()
    now = datetime(2026, 12, 21, 5, 45, 0, tzinfo=timezone.utc)
    cfg = _cfg()

    prop = db.create_proposed_booking(
        room_id="boardroom-b",
        start_utc=now,
        end_utc=now + timedelta(minutes=60),
        now_utc=now,
        guest_name="Rohan",
    )
    assert prop["status"] == "PROPOSED"

    conf = await confirm_booking(db, cal, prop["id"], now)
    assert conf["status"] == "CONFIRMED"
    assert conf["cancel_code"] and len(conf["cancel_code"]) == 4

    # Scheduler transitions CONFIRMED -> AWAITING_CHECKIN at start_ts
    await scheduler_tick(db, cal, None, cfg, now)
    b = db.get_booking(prop["id"])
    assert b["status"] == "AWAITING_CHECKIN"

    # Check in within grace
    checked = await checkin_booking(db, prop["id"], now + timedelta(minutes=2), cfg)
    assert checked["status"] == "CHECKED_IN"

    # End early
    ended = await end_booking_early(db, cal, prop["id"], now + timedelta(minutes=15))
    assert ended["status"] == "COMPLETED"


@pytest.mark.asyncio
async def test_wrong_cancel_code_rejected_and_right_code_succeeds():
    db, cal = _setup()
    now = datetime(2026, 12, 21, 5, 45, 0, tzinfo=timezone.utc)
    prop = db.create_proposed_booking(
        room_id="huddle-a",
        start_utc=now + timedelta(minutes=30),
        end_utc=now + timedelta(minutes=60),
        now_utc=now,
        guest_name="Priya",
    )
    conf = await confirm_booking(db, cal, prop["id"], now)

    wrong_code = "0000" if conf["cancel_code"] != "0000" else "9999"
    with pytest.raises(PermissionError, match="INVALID_CANCEL_CODE"):
        await cancel_booking(db, cal, prop["id"], wrong_code, now)

    cancelled = await cancel_booking(db, cal, prop["id"], conf["cancel_code"], now)
    assert cancelled["status"] == "CANCELLED"


@pytest.mark.asyncio
async def test_expired_proposal_cannot_confirm():
    db, cal = _setup()
    now = datetime(2026, 12, 21, 5, 45, 0, tzinfo=timezone.utc)
    prop = db.create_proposed_booking(
        room_id="huddle-a",
        start_utc=now + timedelta(minutes=30),
        end_utc=now + timedelta(minutes=60),
        now_utc=now,
        ttl_sec=60,
    )
    with pytest.raises(ValueError, match="PROPOSAL_EXPIRED"):
        await confirm_booking(db, cal, prop["id"], now + timedelta(seconds=65))
    assert db.get_booking(prop["id"])["status"] == "EXPIRED"


@pytest.mark.asyncio
async def test_noshow_release_with_demo_time_scale():
    db, cal = _setup()
    now = datetime(2026, 12, 21, 5, 45, 0, tzinfo=timezone.utc)
    cfg = _cfg(scale=10.0)  # 10 min grace -> 60s, 5 min reminder -> 30s

    prop = db.create_proposed_booking(
        room_id="boardroom-b",
        start_utc=now,
        end_utc=now + timedelta(minutes=60),
        now_utc=now,
        guest_name="Ghost User",
    )
    await confirm_booking(db, cal, prop["id"], now)

    # T+0s: AWAITING_CHECKIN
    await scheduler_tick(db, cal, None, cfg, now)
    assert db.get_booking(prop["id"])["status"] == "AWAITING_CHECKIN"

    # T+35s: reminder sent, still AWAITING_CHECKIN
    await scheduler_tick(db, cal, None, cfg, now + timedelta(seconds=35))
    b = db.get_booking(prop["id"])
    assert b["status"] == "AWAITING_CHECKIN"
    assert b["reminder_sent"] == 1

    # T+65s: auto-released
    await scheduler_tick(db, cal, None, cfg, now + timedelta(seconds=65))
    assert db.get_booking(prop["id"])["status"] == "RELEASED"
