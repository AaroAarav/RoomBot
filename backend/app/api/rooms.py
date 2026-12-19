from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request

from app.core.booking_fsm import booking_to_summary
from app.db import fmt_utc, parse_utc, utc_now
from app.schemas import RoomStatusResponse

router = APIRouter(prefix="/api", tags=["rooms"])


@router.get("/rooms")
async def list_rooms(request: Request):
    db = request.app.state.db
    rooms = db.list_rooms(active_only=True)
    return {
        "rooms": [
            {
                "id": r["id"],
                "name": r["name"],
                "capacity": r["capacity"],
                "features": r["features"],
            }
            for r in rooms
        ]
    }


@router.get("/rooms/{room_id}/status", response_model=RoomStatusResponse)
async def get_room_status(room_id: str, request: Request):
    db = request.app.state.db
    cfg = request.app.state.cfg
    room = db.get_room(room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    now_utc = utc_now()
    tz = ZoneInfo(cfg.TIMEZONE)
    today_local = now_utc.astimezone(tz).date()
    day_start_utc = datetime.combine(today_local, time.min, tzinfo=tz).astimezone(ZoneInfo("UTC"))
    day_end_utc = datetime.combine(today_local, time.max, tzinfo=tz).astimezone(ZoneInfo("UTC"))

    bookings = db.list_active_bookings_for_room(room_id, day_start_utc, day_end_utc)

    current_row = None
    next_row = None
    for b in bookings:
        s = parse_utc(b["start_ts"])
        e = parse_utc(b["end_ts"])
        if b["status"] in ("AWAITING_CHECKIN", "CHECKED_IN") or (s <= now_utc < e):
            if current_row is None:
                current_row = b
        elif s > now_utc and next_row is None:
            next_row = b

    status = "FREE"
    checkin_deadline_sec = None
    if current_row is not None:
        if current_row["status"] == "AWAITING_CHECKIN":
            status = "AWAITING_CHECKIN"
            grace_sec = (cfg.CHECKIN_GRACE_MIN * 60) / max(float(cfg.DEMO_TIME_SCALE), 0.01)
            elapsed = (now_utc - parse_utc(current_row["start_ts"])).total_seconds()
            checkin_deadline_sec = max(0, int(round(grace_sec - elapsed)))
        elif current_row["status"] == "CHECKED_IN":
            status = "OCCUPIED"
        else:
            status = "BOOKED"

    return RoomStatusResponse(
        room_id=room["id"],
        room_name=room["name"],
        capacity=room["capacity"],
        status=status,
        current_booking=booking_to_summary(current_row, cfg.TIMEZONE) if current_row else None,
        next_booking=booking_to_summary(next_row, cfg.TIMEZONE) if next_row else None,
        checkin_deadline_sec=checkin_deadline_sec,
        today_schedule=[booking_to_summary(b, cfg.TIMEZONE) for b in bookings],
        server_time_utc=fmt_utc(now_utc),
    )
