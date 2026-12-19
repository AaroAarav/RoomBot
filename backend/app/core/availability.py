from __future__ import annotations

from datetime import datetime, timedelta
from app.db import parse_utc
from app.providers.interfaces import Interval


def overlaps(a_start: datetime, a_end: datetime, busy: list[Interval]) -> bool:
    return any(a_start < b.end and a_end > b.start for b in busy)


async def get_merged_busy(
    db,
    calendar,
    room: dict,
    start_utc: datetime,
    end_utc: datetime,
) -> list[Interval]:
    """Merge external calendar free_busy with local active SQLite bookings."""
    intervals: list[Interval] = []
    if calendar is not None:
        try:
            ext_busy = await calendar.free_busy(room["calendar_id"], start_utc, end_utc)
            intervals.extend(ext_busy)
        except Exception:
            # Fail open to local DB if external calendar is temporarily unreachable
            pass

    local_rows = db.list_active_bookings_for_room(room["id"], start_utc, end_utc)
    seen = {(i.start, i.end) for i in intervals}
    for row in local_rows:
        s = parse_utc(row["start_ts"])
        e = parse_utc(row["end_ts"])
        if (s, e) not in seen:
            intervals.append(
                Interval(
                    start=s,
                    end=e,
                    event_id=row.get("calendar_event_id"),
                    summary=row.get("booker_name"),
                )
            )
            seen.add((s, e))

    intervals.sort(key=lambda x: x.start)
    return intervals


def find_alternatives(
    req_room: dict,
    all_rooms: list[dict],
    busy_by_room: dict[str, list[Interval]],
    req_start: datetime,
    req_end: datetime,
    attendees: int | None,
    wh_end_utc: datetime,
) -> list[dict]:
    """Returns at most 2 ranked alternatives: same-room next slot, shortened, or other room."""
    dur = req_end - req_start
    candidates: list[dict] = []

    # 1. Another room with enough capacity at the EXACT requested time
    needed_cap = attendees or 1
    for r in all_rooms:
        if r["id"] == req_room["id"] or r["capacity"] < needed_cap:
            continue
        if not overlaps(req_start, req_end, busy_by_room.get(r["id"], [])):
            cap_waste = r["capacity"] - needed_cap
            candidates.append({
                "score": 10 + cap_waste,  # Strongest: exact time match
                "room_id": r["id"],
                "room_name": r["name"],
                "start_ts": req_start,
                "end_ts": req_end,
                "kind": "other_room",
            })

    # 2. Nearest free slot in the SAME room (if capacity fits)
    if req_room["capacity"] >= needed_cap:
        same_busy = sorted(busy_by_room.get(req_room["id"], []), key=lambda x: x.start)
        # 2a. Shortened booking starting at req_start (if >= 15 min free before next meeting)
        next_block = next((b for b in same_busy if b.start > req_start), None)
        if not overlaps(req_start, req_start + timedelta(minutes=15), same_busy) and next_block:
            avail_min = int((next_block.start - req_start).total_seconds() // 60)
            if 15 <= avail_min < int(dur.total_seconds() // 60):
                candidates.append({
                    "score": 25,
                    "room_id": req_room["id"],
                    "room_name": req_room["name"],
                    "start_ts": req_start,
                    "end_ts": next_block.start,
                    "kind": "shortened",
                })

        # 2b. Next full-duration free slot in same room before working hours end
        cursor = req_start
        for b in same_busy:
            if b.end <= cursor:
                continue
            if cursor + dur <= b.start:
                break
            cursor = max(cursor, b.end)
        if cursor + dur <= wh_end_utc:
            delay_min = int((cursor - req_start).total_seconds() // 60)
            candidates.append({
                "score": 20 + delay_min / 5.0,
                "room_id": req_room["id"],
                "room_name": req_room["name"],
                "start_ts": cursor,
                "end_ts": cursor + dur,
                "kind": "next_slot",
            })

    # Lower score is better; cap strictly at 2 for voice clarity
    candidates.sort(key=lambda c: c["score"])
    return [
        {**c, "id": f"opt{i + 1}"}
        for i, c in enumerate(candidates[:2])
    ]
