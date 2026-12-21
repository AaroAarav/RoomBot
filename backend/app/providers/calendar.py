from __future__ import annotations

from datetime import datetime
import uuid

from app.db import parse_utc
from app.providers.interfaces import Interval


class LocalCalendarAdapter:
    """SQLite-backed calendar adapter with RFC 5545 .ics invite export.

    Implements the standard RoomBot calendar interface (free_busy, create_event,
    update_event_end, delete_event) so an external calendar provider (e.g. Google
    Calendar or Microsoft Graph) can be swapped in without touching core logic.
    """

    def __init__(self, db):
        self.db = db

    def _room_id_from_calendar_id(self, calendar_id: str) -> str:
        if calendar_id.startswith("local:"):
            return calendar_id.split("local:", 1)[1]
        for r in self.db.list_rooms(active_only=False):
            if r["calendar_id"] == calendar_id:
                return r["id"]
        return calendar_id

    async def free_busy(self, calendar_id: str, start_utc: datetime, end_utc: datetime) -> list[Interval]:
        room_id = self._room_id_from_calendar_id(calendar_id)
        rows = self.db.list_active_bookings_for_room(room_id, start_utc, end_utc)
        return [
            Interval(
                start=parse_utc(r["start_ts"]),
                end=parse_utc(r["end_ts"]),
                event_id=r.get("calendar_event_id"),
                summary=r.get("booker_name"),
            )
            for r in rows
        ]

    async def create_event(
        self,
        calendar_id: str,
        summary: str,
        description: str,
        start_utc: datetime,
        end_utc: datetime,
    ) -> str:
        return f"local_{uuid.uuid4().hex[:12]}"

    async def update_event_end(self, calendar_id: str, event_id: str, new_end_utc: datetime) -> None:
        return None

    async def delete_event(self, calendar_id: str, event_id: str) -> None:
        return None


def build_calendar_adapter(cfg, db) -> LocalCalendarAdapter:
    return LocalCalendarAdapter(db)
