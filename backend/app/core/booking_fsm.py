from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime, timedelta
import random
from typing import Optional

from app.core.availability import get_merged_busy, overlaps
from app.core.timeparse import format_local_time
from app.db import parse_utc
from app.schemas import BookingSummary

_ROOM_LOCKS: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def booking_to_summary(
    booking: dict,
    tz_name: str = "Asia/Kolkata",
    *,
    include_cancel_code: bool = False,
) -> BookingSummary:
    start_dt = parse_utc(booking["start_ts"])
    end_dt = parse_utc(booking["end_ts"])
    return BookingSummary(
        id=booking["id"],
        room_id=booking["room_id"],
        room_name=booking["room_name"],
        booker_name=booking["booker_name"],
        attendees=booking.get("attendees"),
        start_ts=booking["start_ts"],
        end_ts=booking["end_ts"],
        start_local=format_local_time(start_dt, tz_name),
        end_local=format_local_time(end_dt, tz_name),
        status=booking["status"],
        sync_state=booking["sync_state"],
        cancel_code=booking.get("cancel_code") if include_cancel_code else None,
    )


async def confirm_booking(
    db,
    calendar,
    booking_id: str,
    now_utc: datetime,
    *,
    notify=None,
    session_id: Optional[str] = None,
) -> dict:
    booking = db.get_booking(booking_id)
    if not booking or booking["status"] != "PROPOSED":
        if booking and booking["status"] == "EXPIRED":
            raise ValueError("PROPOSAL_EXPIRED")
        raise ValueError("INVALID_STATE")
    if booking.get("proposed_expires_at") and now_utc > parse_utc(booking["proposed_expires_at"]):
        db.update_booking_status(booking_id, "EXPIRED", now_utc, expected_status="PROPOSED")
        db.log_event("booking_expired", session_id=session_id, booking_id=booking_id, room_id=booking["room_id"], now_utc=now_utc)
        raise ValueError("PROPOSAL_EXPIRED")

    room = db.get_room(booking["room_id"])
    start_utc, end_utc = parse_utc(booking["start_ts"]), parse_utc(booking["end_ts"])

    async with _ROOM_LOCKS[room["id"]]:
        # Re-read booking inside lock in case another concurrent request already processed it
        booking = db.get_booking(booking_id)
        if not booking or booking["status"] != "PROPOSED":
            raise ValueError("INVALID_STATE")

        # Re-check BOTH external calendar and local active bookings
        busy = await get_merged_busy(db, calendar, room, start_utc, end_utc)
        if overlaps(start_utc, end_utc, busy):
            db.update_booking_status(booking_id, "CANCELLED", now_utc, expected_status="PROPOSED")
            db.log_event("booking_race_lost", session_id=session_id, booking_id=booking_id, room_id=room["id"], now_utc=now_utc)
            raise ValueError("SLOT_TAKEN_RACE")

        cancel_code = f"{random.randint(1000, 9999)}"
        summary = f"RoomBot: {booking['booker_name']}"
        desc = f"Booked via RoomBot kiosk. Booking ID: {booking_id}"
        try:
            event_id = await calendar.create_event(room["calendar_id"], summary, desc, start_utc, end_utc)
            sync_state = "synced"
        except Exception as exc:
            event_id, sync_state = None, "pending_sync"
            db.log_event(
                "calendar_sync_pending",
                session_id=session_id,
                booking_id=booking_id,
                room_id=room["id"],
                payload={"err": str(exc)},
                now_utc=now_utc,
            )

        updated = db.mark_confirmed(booking_id, cancel_code, event_id, sync_state, now_utc)
        if not updated:
            raise ValueError("INVALID_STATE")

        db.log_event(
            "booking_confirmed",
            session_id=session_id,
            booking_id=booking_id,
            room_id=room["id"],
            payload={"sync_state": sync_state, "calendar_event_id": event_id},
            now_utc=now_utc,
        )
        confirmed = db.get_booking(booking_id)

    if notify is not None and confirmed:
        try:
            start_local = format_local_time(parse_utc(confirmed["start_ts"]))
            end_local = format_local_time(parse_utc(confirmed["end_ts"]))
            await notify.send(
                confirmed.get("person") or {"full_name": confirmed["booker_name"]},
                f"RoomBot Confirmed: {confirmed['room_name']} ({start_local} - {end_local}) for {confirmed['booker_name']}. Cancel PIN: {cancel_code}",
            )
        except Exception:
            pass

    return confirmed


async def checkin_booking(
    db,
    booking_id: str,
    now_utc: datetime,
    cfg,
    *,
    session_id: Optional[str] = None,
) -> dict:
    booking = db.get_booking(booking_id)
    if not booking:
        raise KeyError("BOOKING_NOT_FOUND")
    if booking["status"] != "AWAITING_CHECKIN":
        # Allow early check-in if CONFIRMED and within 5 minutes of start_ts?
        # Spec §7.1 strictly transitions AWAITING_CHECKIN -> CHECKED_IN
        raise ValueError("INVALID_STATE")

    grace_sec = (cfg.CHECKIN_GRACE_MIN * 60) / cfg.DEMO_TIME_SCALE
    elapsed = (now_utc - parse_utc(booking["start_ts"])).total_seconds()
    if elapsed > grace_sec:
        raise ValueError("GRACE_EXPIRED")

    ok = db.update_booking_status(booking_id, "CHECKED_IN", now_utc, expected_status="AWAITING_CHECKIN")
    if not ok:
        raise ValueError("INVALID_STATE")

    db.log_event(
        "booking_checked_in",
        session_id=session_id,
        booking_id=booking_id,
        room_id=booking["room_id"],
        now_utc=now_utc,
    )
    return db.get_booking(booking_id)


async def end_booking_early(
    db,
    calendar,
    booking_id: str,
    now_utc: datetime,
    *,
    session_id: Optional[str] = None,
) -> dict:
    booking = db.get_booking(booking_id)
    if not booking:
        raise KeyError("BOOKING_NOT_FOUND")
    if booking["status"] != "CHECKED_IN":
        raise ValueError("INVALID_STATE")

    start_utc = parse_utc(booking["start_ts"])
    elapsed_sec = (now_utc - start_utc).total_seconds()

    if booking.get("calendar_event_id"):
        try:
            if elapsed_sec < 60:
                await calendar.delete_event(booking["calendar_id"], booking["calendar_event_id"])
            else:
                await calendar.update_event_end(booking["calendar_id"], booking["calendar_event_id"], now_utc)
        except Exception as exc:
            db.log_event(
                "provider_error",
                session_id=session_id,
                booking_id=booking_id,
                room_id=booking["room_id"],
                payload={"provider": "calendar", "op": "end_early", "err": str(exc)},
                now_utc=now_utc,
            )

    ok = db.update_booking_end_and_complete(booking_id, now_utc, now_utc)
    if not ok:
        raise ValueError("INVALID_STATE")

    db.log_event(
        "booking_ended_early",
        session_id=session_id,
        booking_id=booking_id,
        room_id=booking["room_id"],
        now_utc=now_utc,
    )
    return db.get_booking(booking_id)


async def cancel_booking(
    db,
    calendar,
    booking_id: str,
    cancel_code: Optional[str],
    now_utc: datetime,
    *,
    notify=None,
    session_id: Optional[str] = None,
) -> dict:
    booking = db.get_booking(booking_id)
    if not booking:
        raise KeyError("BOOKING_NOT_FOUND")
    if booking["status"] not in ("CONFIRMED", "AWAITING_CHECKIN"):
        raise ValueError("INVALID_STATE")

    if not cancel_code or booking.get("cancel_code") != str(cancel_code).strip():
        db.log_event(
            "cancel_auth_failed",
            session_id=session_id,
            booking_id=booking_id,
            room_id=booking["room_id"],
            payload={"provided_code_present": bool(cancel_code)},
            now_utc=now_utc,
        )
        raise PermissionError("INVALID_CANCEL_CODE")

    if booking.get("calendar_event_id"):
        try:
            await calendar.delete_event(booking["calendar_id"], booking["calendar_event_id"])
        except Exception as exc:
            db.log_event(
                "calendar_delete_failed",
                session_id=session_id,
                booking_id=booking_id,
                room_id=booking["room_id"],
                payload={"err": str(exc)},
                now_utc=now_utc,
            )

    ok = db.update_booking_status(booking_id, "CANCELLED", now_utc, expected_status=booking["status"])
    if not ok:
        raise ValueError("INVALID_STATE")

    db.log_event(
        "booking_cancelled",
        session_id=session_id,
        booking_id=booking_id,
        room_id=booking["room_id"],
        now_utc=now_utc,
    )

    if notify is not None:
        try:
            await notify.send(
                booking.get("person") or {"full_name": booking["booker_name"]},
                f"RoomBot Cancelled: {booking['room_name']} booking for {booking['booker_name']} was cancelled.",
            )
        except Exception:
            pass

    return db.get_booking(booking_id)


def _ics_escape(value: str) -> str:
    return (
        str(value or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def generate_ics(booking: dict) -> str:
    """Generate a strict RFC 5545 .ics calendar invite (CRLF line endings)."""
    start_dt = parse_utc(booking["start_ts"]).strftime("%Y%m%dT%H%M%SZ")
    end_dt = parse_utc(booking["end_ts"]).strftime("%Y%m%dT%H%M%SZ")
    created_dt = parse_utc(booking["created_at"]).strftime("%Y%m%dT%H%M%SZ")
    uid = f"{booking['id']}@roombot.local"
    room_name = _ics_escape(booking["room_name"])
    booker_name = _ics_escape(booking["booker_name"])
    summary = f"RoomBot: {room_name} ({booker_name})"
    attendees_note = f" | Attendees: {booking['attendees']}" if booking.get("attendees") else ""
    description = _ics_escape(
        f"Room: {booking['room_name']} | Booked by: {booking['booker_name']}"
        f"{attendees_note} | Status: {booking['status']} | Booking ID: {booking['id']}"
    )
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//RoomBot//Kiosk//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{created_dt}",
        f"DTSTART:{start_dt}",
        f"DTEND:{end_dt}",
        f"SUMMARY:{summary}",
        f"LOCATION:{room_name}",
        f"DESCRIPTION:{description}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"
