"""Standalone Google Calendar smoke test (free_busy -> create_event -> delete_event).

Run after configuring GOOGLE_SERVICE_ACCOUNT_JSON and sharing room calendars:
    python backend/scripts/test_gcal.py <calendar_id>
"""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings
from app.providers.calendar import GoogleCalendarAdapter


async def run_smoke(calendar_id: str) -> None:
    cfg = get_settings()
    key_path = Path(cfg.GOOGLE_SERVICE_ACCOUNT_JSON)
    if not key_path.is_absolute():
        key_path = (BACKEND_DIR / key_path).resolve()

    if not key_path.exists():
        print(f"ERROR: Service account JSON not found at {key_path}")
        print("See DESIGN.md §14.2 to set up Google Calendar or use CALENDAR_MODE=local.")
        sys.exit(1)

    adapter = GoogleCalendarAdapter(str(key_path))
    now_utc = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    start_utc = now_utc + timedelta(hours=1)
    end_utc = start_utc + timedelta(minutes=30)

    print(f"1. Checking free_busy on {calendar_id} ({start_utc.isoformat()} -> {end_utc.isoformat()})...")
    busy = await adapter.free_busy(calendar_id, start_utc, end_utc)
    print(f"   Found {len(busy)} busy interval(s).")

    print("2. Creating smoke-test event...")
    event_id = await adapter.create_event(
        calendar_id,
        summary="RoomBot Smoke Test",
        description="Automated test from backend/scripts/test_gcal.py",
        start_utc=start_utc,
        end_utc=end_utc,
    )
    print(f"   Created event_id={event_id}")

    print("3. Re-checking free_busy to confirm visibility...")
    busy_after = await adapter.free_busy(calendar_id, start_utc, end_utc)
    print(f"   Found {len(busy_after)} busy interval(s).")

    print("4. Deleting smoke-test event...")
    await adapter.delete_event(calendar_id, event_id)
    print("   Deleted successfully. Google Calendar integration verified!")


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python backend/scripts/test_gcal.py <calendar_id>")
        sys.exit(1)
    asyncio.run(run_smoke(sys.argv[1]))


if __name__ == "__main__":
    main()
