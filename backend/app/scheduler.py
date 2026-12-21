from __future__ import annotations

import asyncio
from datetime import datetime
import logging

from app.db import parse_utc, utc_now

logger = logging.getLogger("roombot.scheduler")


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

    # 5. Prune old logs/sessions beyond retention window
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
