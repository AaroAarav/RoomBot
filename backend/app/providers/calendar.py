from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Optional
import uuid

from app.db import parse_utc
from app.providers.interfaces import Interval

SCOPES = ["https://www.googleapis.com/auth/calendar"]


class GoogleCalendarAdapter:
    def __init__(self, key_path: str):
        from google.oauth2 import service_account
        from googleapiclient.discovery import build

        creds = service_account.Credentials.from_service_account_file(key_path, scopes=SCOPES)
        self.service = build("calendar", "v3", credentials=creds, cache_discovery=False)

    async def free_busy(self, calendar_id: str, start_utc: datetime, end_utc: datetime) -> list[Interval]:
        body = {
            "timeMin": start_utc.isoformat(),
            "timeMax": end_utc.isoformat(),
            "items": [{"id": calendar_id}],
        }
        res = await asyncio.to_thread(lambda: self.service.freebusy().query(body=body).execute())
        busy = res["calendars"][calendar_id].get("busy", [])
        return [
            Interval(parse_utc(b["start"]), parse_utc(b["end"]))
            for b in busy
        ]

    async def create_event(
        self,
        calendar_id: str,
        summary: str,
        description: str,
        start_utc: datetime,
        end_utc: datetime,
    ) -> str:
        body = {
            "summary": summary,
            "description": description,
            "start": {"dateTime": start_utc.isoformat()},
            "end": {"dateTime": end_utc.isoformat()},
        }
        ev = await asyncio.to_thread(
            lambda: self.service.events().insert(calendarId=calendar_id, body=body).execute()
        )
        return ev["id"]

    async def update_event_end(self, calendar_id: str, event_id: str, new_end_utc: datetime) -> None:
        body = {"end": {"dateTime": new_end_utc.isoformat()}}
        await asyncio.to_thread(
            lambda: self.service.events().patch(calendarId=calendar_id, eventId=event_id, body=body).execute()
        )

    async def delete_event(self, calendar_id: str, event_id: str) -> None:
        await asyncio.to_thread(
            lambda: self.service.events().delete(calendarId=calendar_id, eventId=event_id).execute()
        )

    async def get_event(self, calendar_id: str, event_id: str) -> Optional[Interval]:
        try:
            ev = await asyncio.to_thread(
                lambda: self.service.events().get(calendarId=calendar_id, eventId=event_id).execute()
            )
            if ev.get("status") == "cancelled":
                return None
            s = ev.get("start", {}).get("dateTime")
            e = ev.get("end", {}).get("dateTime")
            if not s or not e:
                return None
            return Interval(start=parse_utc(s), end=parse_utc(e), event_id=event_id, summary=ev.get("summary"))
        except Exception:
            return None


class LocalCalendarAdapter:
    """SQLite-backed fallback calendar adapter for CALENDAR_MODE=local (§14.4)."""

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


def build_calendar_adapter(cfg, db):
    if cfg.CALENDAR_MODE.lower() == "google":
        key_path = Path(cfg.GOOGLE_SERVICE_ACCOUNT_JSON)
        if not key_path.is_absolute():
            backend_dir = Path(__file__).resolve().parents[2]
            key_path = (backend_dir / key_path).resolve()
        if key_path.exists():
            return GoogleCalendarAdapter(str(key_path))
    return LocalCalendarAdapter(db)
