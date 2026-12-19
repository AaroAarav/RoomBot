import asyncio
from datetime import datetime, timedelta, timezone
import pytest

from app.core.booking_fsm import confirm_booking
from app.db import Database
from app.providers.calendar import LocalCalendarAdapter
from scripts.seed import seed_database


class CountingCalendar(LocalCalendarAdapter):
    def __init__(self, db):
        super().__init__(db)
        self.create_calls = 0

    async def create_event(self, calendar_id, summary, description, start_utc, end_utc):
        # Introduce a small async yield to maximize race contention
        await asyncio.sleep(0.02)
        self.create_calls += 1
        return await super().create_event(calendar_id, summary, description, start_utc, end_utc)


@pytest.mark.asyncio
async def test_concurrent_confirm_only_one_wins():
    db = Database(":memory:")
    seed_database(db)
    cal = CountingCalendar(db)

    now = datetime(2026, 12, 21, 5, 45, 0, tzinfo=timezone.utc)
    start = now + timedelta(minutes=15)
    end = start + timedelta(minutes=30)

    b1 = db.create_proposed_booking(room_id="boardroom-b", start_utc=start, end_utc=end, now_utc=now, guest_name="User A")
    b2 = db.create_proposed_booking(room_id="boardroom-b", start_utc=start, end_utc=end, now_utc=now, guest_name="User B")

    results = await asyncio.gather(
        confirm_booking(db, cal, b1["id"], now),
        confirm_booking(db, cal, b2["id"], now),
        return_exceptions=True,
    )

    successes = [r for r in results if isinstance(r, dict)]
    errors = [r for r in results if isinstance(r, Exception)]

    assert len(successes) == 1
    assert successes[0]["status"] == "CONFIRMED"
    assert len(errors) == 1
    assert isinstance(errors[0], ValueError)
    assert str(errors[0]) == "SLOT_TAKEN_RACE"
    assert cal.create_calls == 1
