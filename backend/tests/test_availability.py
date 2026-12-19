from datetime import datetime, timezone

from app.core.availability import find_alternatives, overlaps
from app.providers.interfaces import Interval


def _utc(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 21, hour, minute, 0, tzinfo=timezone.utc)


ROOMS = [
    {"id": "huddle-a", "name": "Huddle A", "capacity": 4},
    {"id": "boardroom-b", "name": "Boardroom B", "capacity": 8},
    {"id": "studio-c", "name": "Studio C", "capacity": 12},
]


def test_exact_overlap_detected():
    busy = [Interval(_utc(8, 30), _utc(9, 30))]
    assert overlaps(_utc(8, 30), _utc(9, 30), busy) is True
    assert overlaps(_utc(9, 0), _utc(10, 0), busy) is True


def test_edge_touching_slots_not_conflict():
    busy = [Interval(_utc(8, 30), _utc(9, 30))]
    assert overlaps(_utc(9, 30), _utc(10, 30), busy) is False
    assert overlaps(_utc(7, 30), _utc(8, 30), busy) is False


def test_capacity_filter_skips_small_rooms():
    busy = {"huddle-a": [], "boardroom-b": [Interval(_utc(8, 30), _utc(9, 30))], "studio-c": []}
    alts = find_alternatives(
        req_room=ROOMS[1],
        all_rooms=ROOMS,
        busy_by_room=busy,
        req_start=_utc(8, 30),
        req_end=_utc(9, 30),
        attendees=6,
        wh_end_utc=_utc(13, 30),
    )
    assert len(alts) <= 2
    assert all(a["room_id"] != "huddle-a" for a in alts)
    assert alts[0]["room_id"] == "studio-c"
    assert alts[0]["kind"] == "other_room"


def test_shortened_slot_offered_when_at_least_15_min_free():
    # Requested 08:30-09:30, busy starts at 09:00 -> 30 min shortened available
    busy = {
        "huddle-a": [Interval(_utc(8, 30), _utc(10, 0))],
        "boardroom-b": [Interval(_utc(9, 0), _utc(10, 0))],
        "studio-c": [Interval(_utc(8, 30), _utc(10, 0))],
    }
    alts = find_alternatives(
        req_room=ROOMS[1],
        all_rooms=ROOMS,
        busy_by_room=busy,
        req_start=_utc(8, 30),
        req_end=_utc(9, 30),
        attendees=4,
        wh_end_utc=_utc(13, 30),
    )
    kinds = {a["kind"] for a in alts}
    assert "shortened" in kinds
    assert "next_slot" in kinds
    assert len(alts) == 2


def test_strict_max_2_alternatives_cap():
    busy = {
        "huddle-a": [Interval(_utc(8, 30), _utc(9, 30))],
        "boardroom-b": [],
        "studio-c": [],
    }
    alts = find_alternatives(
        req_room=ROOMS[0],
        all_rooms=ROOMS,
        busy_by_room=busy,
        req_start=_utc(8, 30),
        req_end=_utc(9, 30),
        attendees=2,
        wh_end_utc=_utc(13, 30),
    )
    assert len(alts) == 2
    assert [a["id"] for a in alts] == ["opt1", "opt2"]
