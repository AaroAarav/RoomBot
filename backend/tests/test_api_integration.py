from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Database
from app.main import create_app
from app.providers.calendar import LocalCalendarAdapter
from app.providers.llm import _template_phrase_reply
from app.scheduler import scheduler_tick
from scripts.seed import seed_database


class MockLLM:
    def __init__(self, responses: list[dict]):
        self._responses = list(responses)

    async def extract_intent(self, transcript: str, context: dict) -> dict:
        if self._responses:
            return self._responses.pop(0)
        return {"action": "unknown", "confidence": 0.1, "language": "hinglish"}

    async def phrase_reply(self, state: str, facts: dict, language: str) -> str:
        return _template_phrase_reply(state, facts, language)


class MockTTS:
    async def synthesize(self, text: str, language: str):
        return None, None


class MockNotify:
    def __init__(self):
        self.sent = []

    async def send(self, person: dict, message: str) -> bool:
        self.sent.append((person, message))
        return True


class FlakyCalendar(LocalCalendarAdapter):
    def __init__(self, db):
        super().__init__(db)
        self.should_fail = True

    async def create_event(self, calendar_id, summary, description, start_utc, end_utc):
        if self.should_fail:
            raise RuntimeError("GCal 503 Unavailable")
        return await super().create_event(calendar_id, summary, description, start_utc, end_utc)


def _tomorrow_slot_iso(hour: int = 14, minute: int = 0) -> str:
    tz = ZoneInfo("Asia/Kolkata")
    tomorrow = (datetime.now(timezone.utc).astimezone(tz) + timedelta(days=1)).date()
    dt = datetime(tomorrow.year, tomorrow.month, tomorrow.day, hour, minute, 0, tzinfo=tz)
    return dt.isoformat(timespec="seconds")


def _make_client(llm_responses: list[dict], *, calendar=None, rate_limit: int = 100):
    db = Database(":memory:")
    seed_database(db)
    cfg = Settings(TTS_PROVIDER="browser", NOTIFY_PROVIDER="console", RATE_LIMIT_PER_MIN=rate_limit)
    cal = calendar or LocalCalendarAdapter(db)
    app = create_app(
        cfg=cfg,
        db=db,
        calendar_provider=cal,
        llm_provider=MockLLM(llm_responses),
        tts_provider=MockTTS(),
        notify_provider=MockNotify(),
        start_scheduler=False,
    )
    return TestClient(app), db, cal, cfg


def test_happy_path_book_and_confirm():
    slot = _tomorrow_slot_iso(14, 0)
    client, db, _, _ = _make_client([
        {"action": "book", "start_iso": slot, "duration_min": 30, "attendees": 4, "language": "en", "confidence": 0.95},
        {"action": "confirm", "person_name": "Rohan Verma", "language": "en", "confidence": 0.96},
    ])

    r1 = client.post("/api/turn/text", json={"room_id": "boardroom-b", "text": "book tomorrow 2pm 30m"})
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["state"] == "CONFIRMING"
    assert d1["booking"]["status"] == "PROPOSED"

    r2 = client.post(
        "/api/turn/text",
        json={"room_id": "boardroom-b", "text": "yes, Rohan Verma", "session_id": d1["session_id"]},
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["state"] == "DONE"
    assert d2["booking"]["status"] == "CONFIRMED"
    assert d2["booking"]["cancel_code"] and len(d2["booking"]["cancel_code"]) == 4

    # .ics export works and is strict RFC 5545
    booking_id = d2["booking"]["id"]
    ics = client.get(f"/api/bookings/{booking_id}/ics")
    assert ics.status_code == 200
    assert "text/calendar" in ics.headers["content-type"]
    assert f"roombot-boardroom-b-{booking_id[:8]}.ics" in ics.headers["content-disposition"]
    raw_ics = ics.content.decode("utf-8")
    assert "\r\n" in raw_ics
    assert "BEGIN:VCALENDAR\r\n" in raw_ics
    assert "PRODID:-//RoomBot//Kiosk//EN\r\n" in raw_ics
    assert "METHOD:PUBLISH\r\n" in raw_ics
    assert "SUMMARY:RoomBot: Boardroom B (Rohan Verma)\r\n" in raw_ics
    assert "LOCATION:Boardroom B\r\n" in raw_ics


def test_conflict_returns_max_2_options_and_tap_opt1_proposes():
    slot = _tomorrow_slot_iso(15, 0)
    slot_utc = datetime.fromisoformat(slot).astimezone(timezone.utc)
    client, db, _, _ = _make_client([
        {"action": "book", "start_iso": slot, "duration_min": 60, "attendees": 4, "language": "hinglish", "confidence": 0.94},
    ])

    # Seed an existing CONFIRMED booking at 15:00-16:00 in boardroom-b
    existing = db.create_proposed_booking(
        room_id="boardroom-b",
        start_utc=slot_utc,
        end_utc=slot_utc + timedelta(minutes=60),
        now_utc=datetime.now(timezone.utc),
        guest_name="Existing",
    )
    db.mark_confirmed(existing["id"], "1234", "local_existing", "synced", datetime.now(timezone.utc))

    r1 = client.post("/api/turn/text", json={"room_id": "boardroom-b", "text": "3 se 4 book karo"})
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["state"] == "COLLECTING"
    assert 1 <= len(d1["options"]) <= 2
    assert d1["options"][0]["id"] == "opt1"

    r2 = client.post(
        "/api/turn/text",
        json={"room_id": "boardroom-b", "text": "option 1", "session_id": d1["session_id"], "chosen_option": "opt1"},
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["state"] == "CONFIRMING"
    assert d2["booking"]["status"] == "PROPOSED"


def test_two_consecutive_low_confidence_turns_trigger_fallback_ui():
    client, _, _, _ = _make_client([
        {"action": "unknown", "confidence": 0.2, "language": "hinglish"},
        {"action": "unknown", "confidence": 0.3, "language": "hinglish"},
    ])
    r1 = client.post("/api/turn/text", json={"room_id": "huddle-a", "text": "mumble 1"})
    assert r1.status_code == 200
    assert r1.json()["needs_fallback_ui"] is False

    r2 = client.post(
        "/api/turn/text",
        json={"room_id": "huddle-a", "text": "mumble 2", "session_id": r1.json()["session_id"]},
    )
    assert r2.status_code == 200
    assert r2.json()["needs_fallback_ui"] is True


def test_calendar_adapter_failure_still_commits_local_booking():
    db = Database(":memory:")
    seed_database(db)
    flaky = FlakyCalendar(db)
    slot = _tomorrow_slot_iso(11, 0)
    cfg = Settings(TTS_PROVIDER="browser", NOTIFY_PROVIDER="console")
    app = create_app(
        cfg=cfg,
        db=db,
        calendar_provider=flaky,
        llm_provider=MockLLM([
            {"action": "book", "start_iso": slot, "duration_min": 30, "language": "en", "confidence": 0.95},
        ]),
        tts_provider=MockTTS(),
        notify_provider=MockNotify(),
        start_scheduler=False,
    )
    client = TestClient(app)
    r1 = client.post("/api/turn/text", json={"room_id": "huddle-a", "text": "book tomorrow 11am"})
    booking_id = r1.json()["booking"]["id"]

    r_conf = client.post(f"/api/bookings/{booking_id}/confirm", json={"person_name": "Rohan Verma"})
    assert r_conf.status_code == 200
    assert r_conf.json()["status"] == "CONFIRMED"
    assert r_conf.json()["sync_state"] == "pending_sync"


def test_cancel_wrong_pin_403_and_right_pin_200():
    slot = _tomorrow_slot_iso(16, 0)
    client, _, _, _ = _make_client([
        {"action": "book", "start_iso": slot, "duration_min": 30, "language": "en", "confidence": 0.95},
    ])
    r1 = client.post("/api/turn/text", json={"room_id": "studio-c", "text": "book tomorrow 4pm"})
    booking_id = r1.json()["booking"]["id"]

    r_conf = client.post(f"/api/bookings/{booking_id}/confirm", json={"person_name": "Ananya Iyer"})
    pin = r_conf.json()["cancel_code"]
    wrong_pin = "0000" if pin != "0000" else "9999"

    r_bad = client.post(f"/api/bookings/{booking_id}/cancel", json={"cancel_code": wrong_pin})
    assert r_bad.status_code == 403

    r_ok = client.post(f"/api/bookings/{booking_id}/cancel", json={"cancel_code": pin})
    assert r_ok.status_code == 200
    assert r_ok.json()["status"] == "CANCELLED"


def test_health_and_events_endpoints():
    client, _, _, _ = _make_client([])
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"
    assert h.json()["calendar_mode"] == "local_ics"

    rooms = client.get("/api/rooms")
    assert rooms.status_code == 200
    assert len(rooms.json()["rooms"]) == 3

    ev = client.get("/api/events")
    assert ev.status_code == 200
    assert "events" in ev.json()
