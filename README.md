# RoomBot

A voice-driven meeting-room kiosk (**Hindi · Hinglish · English**) built with **React (Vite + Tailwind CSS)**, **FastAPI**, and **SQLite (WAL mode)**. Walk up to any room tablet, tap once, speak naturally (*"paune teen se ek ghante ke liye"* or *"this room for an hour at 3 pm"*), and reserve the room in seconds — with automatic no-show release, Telegram alerts, and one-tap `.ics` calendar invites.

- **Live App:** [https://roombot-bnw3.onrender.com/](https://roombot-bnw3.onrender.com/) (or jump directly to [`/kiosk/boardroom-b`](https://roombot-bnw3.onrender.com/kiosk/boardroom-b))
- **Demo Video:** [Watch Live Walkthrough (Google Drive)](https://drive.google.com/file/d/1ZzC1A96cNXgyrZCzYaiwi4ALYWA2tj60/view?usp=sharing)
- **Design Doc & Failure Log:** [DESIGN.md](DESIGN.md) · [docs/FAILURE_LOG.md](docs/FAILURE_LOG.md)

---

## What It Does

- **Natural Voice Booking (Hindi / Hinglish / English):** Push-to-talk audio (`MediaRecorder` with `webm`/`mp4` fallback) transcribed via Whisper with a Hinglish/Indian-name vocabulary prompt and silence/hallucination filtering.
- **Proactive Conflict Resolution:** Detects overlaps and capacity mismatches, ranking and presenting at most **2 actionable alternatives** (other room at exact time, next free slot, or shortened slot ≥ 15 min) by voice and tappable cards.
- **Ghost-Booking Auto-Release:** Background scheduler transitions `CONFIRMED → AWAITING_CHECKIN` at start time, sends mid-grace Telegram reminders, and auto-releases unchecked bookings (`RELEASED`) after the grace window (`DEMO_TIME_SCALE=10` compresses 10 min → 60 s for live demos).
- **Second-Factor Cancellation:** Generates a 4-digit `cancel_code` at confirmation (displayed with a 20s auto-hide bar and sent to Telegram); cancellations are verified strictly in Python, immune to prompt injection.
- **Universal Calendar Invites (`.ics`) & Touch Fallback:** Every booking exposes a strict RFC 5545 `GET /api/bookings/{id}/ics` invite (Google Calendar / Apple Calendar / Outlook), and a touch time-picker opens automatically after 2 voice failures or mic denial.

---

## Screenshots

| Room Selector | Kiosk Display & Timeline |
|---|---|
| ![Room Selector](docs/screenshots/room.png) | ![Kiosk Dashboard](docs/screenshots/dashboard%20%282%29.png) |

| Booking Confirmation & 4-Digit Cancel PIN | Touch Fallback Time Picker |
|---|---|
| ![Booking Confirmation](docs/screenshots/confirmation.png) | ![Touch Fallback Picker](docs/screenshots/manual.png) |

### Telegram Notifications (Confirmations, Cancel PINs & Check-In Alerts)

![Telegram Notifications](docs/screenshots/telegram.png)

---

## Engineering & Architecture

> **Core Principle: *The LLM proposes, plain code disposes.***

- **Deterministic Rules Boundary:** The LLM only extracts a validated Pydantic `Intent` JSON (with 1 automatic repair retry on schema error). All time/working-hours validation (`timeparse.py`), conflict ranking (`availability.py`), fuzzy name resolution with duplicate-name disambiguation (`people.py`), state transitions, and 4-digit PIN checks (`booking_fsm.py`) run in pure, unit-tested Python.
- **Double-Booking Race Safety:** `confirm_booking()` acquires an in-process per-room `asyncio.Lock`, re-checks free/busy inside the lock, and commits atomically (`WHERE status = 'PROPOSED'`). Verified by `test_race_condition.py`.
- **Low-Latency Voice Pipeline:** Standard states (`CONFIRMING`, `DONE`, `OPTIONS`, `CHECKIN`, `CANCELLED`, validation errors) use deterministic Hinglish/English reply templates instead of a second LLM call, paired with speech-formatted browser TTS (`"3, 3, 8, 9"` for PINs, `"4 PM to 5 PM"` for time ranges).
- **Swappable Provider Adapters:** STT (`groq_whisper` / `sarvam`), LLM (`groq` / `gemini_flash`), TTS (`browser` / `sarvam`), Calendar (`LocalCalendarAdapter` behind `free_busy`/`create_event`/`update_event_end`/`delete_event` so Google Calendar or Microsoft Graph plugs in cleanly), and Notifications (`telegram` / `console`) live behind narrow async interfaces in `backend/app/providers/`.
- **Observability & Metrics:** Every turn, proposal, read-back catch, race loss, and no-show release is logged to SQLite `event_log` (transcripts only, never audio), powering `/api/events` and `/api/metrics`.

---

## Project Structure

```text
RoomBot/
├── DESIGN.md                        # Full architecture, state machines, schemas & trade-offs
├── Dockerfile                       # Multi-stage build (React dist served by FastAPI)
├── docs/
│   ├── FAILURE_LOG.md               # Real failures caught during live testing & fixes
│   ├── eval/time_phrases.json       # 40-phrase Hindi/Hinglish/English time eval set
│   └── screenshots/                 # Kiosk UI & Telegram screenshots
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app, rate limiter, lifespan auto-seed & SPA mount
│   │   ├── db.py                    # SQLite (WAL) DDL, UTC ISO-8601 helpers & queries
│   │   ├── schemas.py               # Pydantic v2 Intent & API contracts
│   │   ├── scheduler.py             # Async tick loop (check-in, reminders, no-show release)
│   │   ├── logging.py               # Canonical event_log kinds & 5 SQL metrics queries
│   │   ├── api/                     # /api/turn, /api/rooms, /api/bookings, /api/health|events|metrics
│   │   ├── core/                    # timeparse, availability, people, booking_fsm, orchestrator
│   │   ├── prompts/                 # Versioned intent_v1.txt & reply_v1.txt
│   │   └── providers/               # Swappable stt, llm, tts, calendar, notify adapters
│   ├── scripts/                     # seed.py, eval_time_phrases.py
│   └── tests/                       # 32 pytest tests (unit, race-condition, API integration)
└── frontend/
    └── src/
        ├── pages/Kiosk.jsx          # 8-state useReducer kiosk machine
        ├── hooks/                   # useRecorder, useAudioPlayer, useRoomStatus (5s poll)
        └── components/              # StatusBanner, TalkButton, TranscriptSubtitle, OptionsPanel,
                                     # CheckInPanel, ScheduleList, TimePickerFallback, CancelModal
```

---

## Verification & Local Run

```powershell
# Run all 32 unit, race-condition, and API integration tests
cd backend && .\.venv\Scripts\python.exe -m pytest tests/ -v

# Start backend (auto-seeds 3 rooms + 10 people on startup)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --workers 1 --port 8000

# Start frontend dev server (optional; FastAPI also serves frontend/dist directly)
cd frontend && npm install && npm run dev
```

Copy `.env.example` to `.env` to add `GROQ_API_KEY` (Whisper STT + LLM) and optional `TELEGRAM_BOT_TOKEN` / `TELEGRAM_DEFAULT_CHAT_ID`.
