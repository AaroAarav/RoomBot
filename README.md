# RoomBot

A voice-driven meeting-room kiosk (Hindi / Hinglish / English) built on **React (Vite + Tailwind CSS)**, **FastAPI (`--workers 1`)**, **SQLite (WAL mode)**, and **Google Calendar API** (with `CALENDAR_MODE=local` + `.ics` fallback).

> **Design Principle:** *The LLM proposes, plain code disposes.* The LLM only extracts structured `Intent` JSON and phrases short spoken replies; deterministic Python (`timeparse.py`, `availability.py`, `people.py`, `booking_fsm.py`) owns time validation, conflict detection, alternative ranking (max 2), per-room `asyncio.Lock` + re-check-before-create, state transitions, and 4-digit `cancel_code` verification.

---

## Demo Video & Screenshots

- **Watch Demo Video:** [RoomBot Live Voice Kiosk Demo (Google Drive)](https://drive.google.com/file/d/1ZzC1A96cNXgyrZCzYaiwi4ALYWA2tj60/view?usp=sharing)

### Kiosk UI Highlights

| Room Selector | Kiosk Display & Timeline |
|---|---|
| ![Room Selector](docs/screenshots/room.png) | ![Kiosk Dashboard](docs/screenshots/dashboard%20%282%29.png) |

| Booking Confirmation & 4-Digit Cancel PIN | Touch Fallback Time Picker |
|---|---|
| ![Booking Confirmation](docs/screenshots/confirmation.png) | ![Touch Fallback Picker](docs/screenshots/manual.png) |

---

## 1. Quickstart (Runs Immediately in Local Mode)

### Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\seed.py
.\.venv\Scripts\python.exe -m uvicorn app.main:app --workers 1 --host 0.0.0.0 --port 8000
```

> Always run uvicorn with `--workers 1` so the in-process per-room `asyncio.Lock` and background scheduler stay single-writer.

### Frontend
```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` (or directly `http://localhost:5173/kiosk/boardroom-b`).

---

## 2. Switching to Live Providers (`.env`)

Copy `.env.example` to `.env` at the repository root and populate the keys you want to activate:

```env
# Voice STT (Groq Whisper large-v3-turbo with Hinglish prompt)
STT_PROVIDER=groq_whisper
GROQ_API_KEY=...

# Intent Extraction & Reply Phrasing (Gemini Flash default, Groq fallback)
LLM_PROVIDER=gemini_flash
GEMINI_API_KEY=...

# TTS (browser speechSynthesis by default; optional Sarvam Bulbul)
TTS_PROVIDER=browser
SARVAM_API_KEY=

# Google Calendar (see DESIGN.md §14.2 for service account setup)
CALENDAR_MODE=google
GOOGLE_SERVICE_ACCOUNT_JSON=./secrets/service-account.json

# Notifications (Telegram Bot API or console logger)
NOTIFY_PROVIDER=telegram
TELEGRAM_BOT_TOKEN=...
```

Verify Google Calendar permissions before starting FastAPI:
```powershell
backend\.venv\Scripts\python.exe backend\scripts\test_gcal.py <your-calendar-id@group.calendar.google.com>
```

---

## 3. Ghost-Booking Auto-Release Demo (`DEMO_TIME_SCALE=10`)

To demonstrate no-show auto-release in 60 seconds instead of 10 minutes:

1. Set in `.env`:
   ```env
   CHECKIN_GRACE_MIN=10
   DEMO_TIME_SCALE=10
   SCHEDULER_TICK_SEC=5
   ```
2. Restart the backend (`uvicorn app.main:app --workers 1 --port 8000`).
3. Open `/kiosk/boardroom-b` and book a slot starting **"abhi se"** (right now). Confirm the booking.
4. Do **not** tap **Check In**:
   - **T+5s:** Banner turns amber (`AWAITING_CHECKIN`) with a live `00:55` countdown and check-in notification fires.
   - **T+30s:** Mid-grace reminder notification fires (`checkin_reminder_sent`).
   - **T+65s:** Booking transitions to `RELEASED`, the Google Calendar event is deleted, release notice fires, and the kiosk banner returns to green **FREE NOW**.

---

## 4. Mobile Tablet Testing Over HTTPS

Mobile Chrome and iOS Safari block `navigator.mediaDevices.getUserMedia` on plain `http://192.168.x.x` LAN URLs. Expose the Vite dev server (which proxies `/api` to FastAPI on port `8000`) via an HTTPS tunnel:

### Option A: Cloudflare Tunnel (no account required)
```powershell
cloudflared tunnel --url http://localhost:5173
```

### Option B: ngrok
```powershell
ngrok http 5173
```

Open the resulting `https://...` URL on your phone or tablet and navigate to `/kiosk/boardroom-b`.

---

## 5. Tests & Evaluation

### Unit, Race-Condition & API Integration Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

### 40-Phrase Hinglish / Hindi / English Time Eval
```powershell
backend\.venv\Scripts\python.exe backend\scripts\eval_time_phrases.py
```

### Observability Endpoints
- `GET /api/health` — provider config & `pending_sync_count`
- `GET /api/events?limit=50` — structured `event_log` stream
- `GET /api/metrics` — SQL metrics (first-attempt parse accuracy, turns/booking, time-to-confirm, read-back catch rate, release success rate)
