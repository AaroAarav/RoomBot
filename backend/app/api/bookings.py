from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Body, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from app.core.booking_fsm import (
    booking_to_summary,
    cancel_booking,
    checkin_booking,
    confirm_booking,
    end_booking_early,
    generate_ics,
)
from app.core.orchestrator import _compute_options
from app.core.people import resolve_person
from app.db import parse_utc, utc_now
from app.schemas import BookingSummary, CancelBookingRequest, ConfirmBookingRequest

router = APIRouter(prefix="/api", tags=["bookings"])


@router.post("/bookings/{booking_id}/confirm", response_model=BookingSummary)
async def api_confirm_booking(
    booking_id: str,
    request: Request,
    body: Optional[ConfirmBookingRequest] = Body(default=None),
):
    db = request.app.state.db
    calendar = request.app.state.calendar
    notify = request.app.state.notify
    cfg = request.app.state.cfg
    now_utc = utc_now()

    booking = db.get_booking(booking_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")

    if body and body.person_name:
        res = resolve_person(body.person_name, db.list_people())
        if res["status"] == "matched":
            db.update_booking_booker(booking_id, person_id=res["person"]["id"], guest_name=None, now_utc=now_utc)
        else:
            db.update_booking_booker(booking_id, person_id=None, guest_name=body.person_name.strip().title(), now_utc=now_utc)

    try:
        confirmed = await confirm_booking(db, calendar, booking_id, now_utc, notify=notify)
        return booking_to_summary(confirmed, cfg.TIMEZONE, include_cancel_code=True)
    except ValueError as err:
        code = str(err)
        if code == "PROPOSAL_EXPIRED":
            raise HTTPException(status_code=410, detail="Proposal expired")
        if code == "SLOT_TAKEN_RACE":
            room = db.get_room(booking["room_id"])
            options = await _compute_options(
                db, calendar, room,
                parse_utc(booking["start_ts"]), parse_utc(booking["end_ts"]),
                booking.get("attendees"), cfg,
            )
            return JSONResponse(
                status_code=409,
                content={
                    "detail": "Slot was just booked",
                    "options": [o.model_dump() for o in options],
                },
            )
        raise HTTPException(status_code=409, detail=f"Invalid booking state: {booking['status']}")


@router.post("/bookings/{booking_id}/check-in", response_model=BookingSummary)
async def api_checkin_booking(booking_id: str, request: Request):
    db = request.app.state.db
    cfg = request.app.state.cfg
    try:
        checked = await checkin_booking(db, booking_id, utc_now(), cfg)
        return booking_to_summary(checked, cfg.TIMEZONE)
    except KeyError:
        raise HTTPException(status_code=404, detail="Booking not found")
    except ValueError as err:
        raise HTTPException(status_code=409, detail=str(err))


@router.post("/bookings/{booking_id}/end", response_model=BookingSummary)
async def api_end_booking(booking_id: str, request: Request):
    db = request.app.state.db
    calendar = request.app.state.calendar
    cfg = request.app.state.cfg
    try:
        ended = await end_booking_early(db, calendar, booking_id, utc_now())
        return booking_to_summary(ended, cfg.TIMEZONE)
    except KeyError:
        raise HTTPException(status_code=404, detail="Booking not found")
    except ValueError as err:
        raise HTTPException(status_code=409, detail=str(err))


@router.post("/bookings/{booking_id}/cancel", response_model=BookingSummary)
async def api_cancel_booking(booking_id: str, body: CancelBookingRequest, request: Request):
    db = request.app.state.db
    calendar = request.app.state.calendar
    notify = request.app.state.notify
    cfg = request.app.state.cfg
    try:
        cancelled = await cancel_booking(db, calendar, booking_id, body.cancel_code, utc_now(), notify=notify)
        return booking_to_summary(cancelled, cfg.TIMEZONE)
    except KeyError:
        raise HTTPException(status_code=404, detail="Booking not found")
    except PermissionError:
        raise HTTPException(status_code=403, detail="Invalid cancel_code")
    except ValueError as err:
        raise HTTPException(status_code=409, detail=str(err))


@router.get("/bookings/{booking_id}/ics")
async def api_booking_ics(booking_id: str, request: Request):
    db = request.app.state.db
    booking = db.get_booking(booking_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    ics_content = generate_ics(booking)
    filename = f"roombot-{booking['room_id']}-{booking_id[:8]}.ics"
    return Response(
        content=ics_content,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
