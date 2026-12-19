from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import logging

from app.db import parse_utc, utc_now

logger = logging.getLogger("roombot.scheduler")


async def retry_calendar_sync(db, calendar, booking: dict, now_utc: datetime) -> None:
    """Retry creating a Google Calendar event for a locally-confirmed pending_sync booking."""
    start_utc = parse_utc(booking["start_ts"])
    end_utc = parse_utc(booking["end_ts"])
    summary = f"RoomBot: {booking['booker_name']}"
    desc = f"Booked via RoomBot kiosk. Booking ID: {booking['id']}"
    try:
        event_id = await calendar.create_event(
            booking["calendar_id"], summary, desc, start_utc, end_utc
        )
        db.update_booking_sync(booking["id"], event_id, "synced", now_utc)
        db.log_event(
            "external_calendar_reconciled",
            booking_id=booking["id"],
            room_id=booking["room_id"],
            payload={"action": "retry_sync_succeeded", "calendar_event_id": event_id},
            now_utc=now_utc,
        )
    except Exception as exc:
        logger.warning("retry_calendar_sync failed for %s: %s", booking["id"], exc)


async def reconcile_external_calendar_changes(db, calendar, now_utc: datetime) -> None:
    """One-way reconciliation for upcoming CONFIRMED bookings created by RoomBot.

    Google Calendar is source of truth: if an event was deleted externally, mark
    local booking CANCELLED; if start/end changed, update local start_ts/end_ts.
    """
    if not hasattr(calendar, "get_event"):
        return

    upcoming = db.find_upcoming_confirmed_synced(now_utc)
    for b in upcoming:
        event_id = b.get("calendar_event_id")
        if not event_id or event_id.startswith("local_"):
            continue
        try:
            ev = await calendar.get_event(b["calendar_id"], event_id)
        except Exception:
            continue

        if ev is None:
            db.update_booking_status(b["id"], "CANCELLED", now_utc, expected_status="CONFIRMED")
            db.log_event(
                "external_calendar_reconciled",
                booking_id=b["id"],
                room_id=b["room_id"],
                payload={"action": "deleted_externally"},
                now_utc=now_utc,
            )
        else:
            ext_start, ext_end = ev.start, ev.end
            cur_start, cur_end = parse_utc(b["start_ts"]), parse_utc(b["end_ts"])
            if ext_start != cur_start or ext_end != cur_end:
                db.update_booking_times(b["id"], ext_start, ext_end, now_utc)
                db.log_event(
                    "external_calendar_reconciled",
                    booking_id=b["id"],
                    room_id=b["room_id"],
                    payload={"action": "time_updated_externally"},
                    now_utc=now_utc,
                )


async def scheduler_tick(db, calendar, notify, cfg, now_utc: datetime) -> None:
    scale = max(float(cfg.DEMO_TIME_SCALE), 0.01)  # e.g. 10 -> 10 min grace becomes 60 sec
    grace_sec = (cfg.CHECKIN_GRACE_MIN * 60) / scale
    reminder_sec = (5 * 60) / scale

    # 1. Expire unconfirmed proposals & stale sessions
    for b in db.find_expired_proposals(now_utc):
        db.update_booking_status(b["id"], "EXPIRED", now_utc, expected_status="PROPOSED")
        db.log_event("booking_expired", booking_id=b["id"], room_id=b["room_id"], now_utc=now_utc)
    db.expire_stale_sessions(now_utc)

    # 2. Start check-in windows (CONFIRMED -> AWAITING_CHECKIN)
    for b in db.find_bookings_to_start_checkin(now_utc):
        db.update_booking_status(b["id"], "AWAITING_CHECKIN", now_utc, expected_status="CONFIRMED")
        db.log_event("checkin_window_started", booking_id=b["id"], room_id=b["room_id"], now_utc=now_utc)
        if notify is not None:
            try:
                await notify.send(
                    b.get("person") or {"full_name": b["booker_name"]},
                    f"Your booking in {b['room_name']} started. Check in within {cfg.CHECKIN_GRACE_MIN} min.",
                )
            except Exception as exc:
                logger.warning("checkin start notify failed: %s", exc)

    # 3. Mid-grace reminder (+5 min scaled) & No-show release (+grace scaled)
    for b in db.find_awaiting_checkin():
        elapsed = (now_utc - parse_utc(b["start_ts"])).total_seconds()
        if elapsed > grace_sec:
            if b.get("calendar_event_id"):
                try:
                    await calendar.delete_event(b["calendar_id"], b["calendar_event_id"])
                except Exception as e:
                    db.log_event(
                        "calendar_delete_failed",
                        booking_id=b["id"],
                        room_id=b["room_id"],
                        payload={"err": str(e)},
                        now_utc=now_utc,
                    )
            db.update_booking_status(b["id"], "RELEASED", now_utc, expected_status="AWAITING_CHECKIN")
            db.log_event("booking_released_noshow", booking_id=b["id"], room_id=b["room_id"], now_utc=now_utc)
            if notify is not None:
                try:
                    await notify.send(
                        b.get("person") or {"full_name": b["booker_name"]},
                        f"{b['room_name']} booking was released (no check-in).",
                    )
                except Exception as exc:
                    logger.warning("noshow release notify failed: %s", exc)
        elif elapsed >= reminder_sec and not b["reminder_sent"]:
            if notify is not None:
                try:
                    await notify.send(
                        b.get("person") or {"full_name": b["booker_name"]},
                        f"Reminder: Check in to {b['room_name']} soon or it auto-releases.",
                    )
                except Exception as exc:
                    logger.warning("reminder notify failed: %s", exc)
            db.mark_reminder_sent(b["id"])
            db.log_event("checkin_reminder_sent", booking_id=b["id"], room_id=b["room_id"], now_utc=now_utc)

    # 4. Complete finished CHECKED_IN bookings
    for b in db.find_finished_checked_in(now_utc):
        db.update_booking_status(b["id"], "COMPLETED", now_utc, expected_status="CHECKED_IN")
        db.log_event("booking_completed", booking_id=b["id"], room_id=b["room_id"], now_utc=now_utc)

    # 5. Retry pending_sync bookings + reconcile external Google Calendar deletions
    for b in db.find_pending_sync():
        await retry_calendar_sync(db, calendar, b, now_utc)
    await reconcile_external_calendar_changes(db, calendar, now_utc)

    # 6. Prune old logs/sessions beyond retention window
    db.prune_old_logs(now_utc, retention_days=cfg.LOG_RETENTION_DAYS)


async def run_scheduler_loop(db, calendar, notify, cfg, stop_event: asyncio.Event) -> None:
    tick_sec = max(1, int(cfg.SCHEDULER_TICK_SEC))
    while not stop_event.is_set():
        try:
            await scheduler_tick(db, calendar, notify, cfg, utc_now())
        except Exception as exc:
            logger.exception("Scheduler tick failed: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=tick_sec)
        except asyncio.TimeoutError:
            pass
