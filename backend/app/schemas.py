from typing import Literal, Optional
from pydantic import BaseModel, Field

ActionType = Literal[
    "book", "check_in", "cancel", "end_early",
    "ask_status", "find_room", "confirm", "deny", "unknown"
]
LanguageType = Literal["hi", "en", "hinglish", "other"]
SessionState = Literal["GREETING", "COLLECTING", "CONFIRMING", "DONE", "TIMEOUT"]


class Intent(BaseModel):
    action: ActionType = "unknown"
    attendees: Optional[int] = Field(default=None, ge=1, le=50)
    start_iso: Optional[str] = None          # ISO-8601 with offset e.g. 2026-12-21T14:30:00+05:30
    duration_min: Optional[int] = Field(default=None, ge=5, le=480)
    person_name: Optional[str] = None
    chosen_option: Optional[str] = None      # "opt1" | "opt2"
    cancel_code: Optional[str] = None        # 4-digit string if spoken
    language: LanguageType = "hinglish"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    ambiguity_reason: Optional[str] = None


class BookingOption(BaseModel):
    id: str                                  # "opt1" | "opt2"
    room_id: str
    room_name: str
    start_ts: str
    end_ts: str
    label: str                               # "Same room, 3:00–4:00 PM"
    kind: Literal["next_slot", "shortened", "other_room"]


class BookingSummary(BaseModel):
    id: str
    room_id: str
    room_name: str
    booker_name: str
    attendees: Optional[int] = None
    start_ts: str
    end_ts: str
    start_local: str                         # "11:15 AM"
    end_local: str                           # "12:15 PM"
    status: str
    sync_state: str
    cancel_code: Optional[str] = None        # Only returned on confirm response!


class TurnTextRequest(BaseModel):
    room_id: str
    text: str = Field(min_length=1, max_length=500)
    session_id: Optional[str] = None
    chosen_option: Optional[str] = None
    language_hint: Optional[LanguageType] = None


class TurnResponse(BaseModel):
    session_id: str
    transcript: str
    reply_text: str
    reply_audio_b64: Optional[str] = None    # null when TTS_PROVIDER=browser
    reply_audio_mime: Optional[str] = None   # "audio/mpeg" | "audio/wav"
    language: LanguageType
    state: SessionState
    booking: Optional[BookingSummary] = None
    options: list[BookingOption] = []
    needs_fallback_ui: bool = False


class ConfirmBookingRequest(BaseModel):
    person_name: Optional[str] = None


class CancelBookingRequest(BaseModel):
    cancel_code: str = Field(pattern=r"^\d{4}$")


class RoomStatusResponse(BaseModel):
    room_id: str
    room_name: str
    capacity: int
    status: Literal["FREE", "BOOKED", "AWAITING_CHECKIN", "OCCUPIED"]
    current_booking: Optional[BookingSummary] = None
    next_booking: Optional[BookingSummary] = None
    checkin_deadline_sec: Optional[int] = None
    today_schedule: list[BookingSummary] = []
    server_time_utc: str
