# RoomBot

A voice-driven meeting-room kiosk (Hindi / Hinglish / English) built on **React (Vite + Tailwind CSS)**, **FastAPI (`--workers 1`)**, **SQLite (WAL mode)**, and a **local SQLite calendar with one-tap RFC 5545 `.ics` invites** (works directly with Google Calendar, Apple Calendar, and Outlook).

> **Design Principle:** *The LLM proposes, plain code disposes.* The LLM only extracts structured `Intent` JSON and phrases short spoken replies; deterministic Python (`timeparse.py`, `availability.py`, `people.py`, `booking_fsm.py`) owns time validation, conflict detection, alternative ranking (max 2), per-room `asyncio.Lock` + re-check-before-create, state transitions, and 4-digit `cancel_code` verification.

---

## Live Deployment, Demo Video & Screenshots

- **Live Kiosk App (Render):** [https://roombot-bnw3.onrender.com/](https://roombot-bnw3.onrender.com/) (or open `/kiosk/boardroom-b` directly)
- **Watch Demo Video:** [RoomBot Live Voice Kiosk Demo (Google Drive)](https://drive.google.com/file/d/1ZzC1A96cNXgyrZCzYaiwi4ALYWA2tj60/view?usp=sharing)

### Kiosk UI Highlights

| Room Selector | Kiosk Display & Timeline |
|---|---|
| ![Room Selector](docs/screenshots/room.png) | ![Kiosk Dashboard](docs/screenshots/dashboard%20%282%29.png) |

| Booking Confirmation & 4-Digit Cancel PIN | Touch Fallback Time Picker |
|---|---|
| ![Booking Confirmation](docs/screenshots/confirmation.png) | ![Touch Fallback Picker](docs/screenshots/manual.png) |

### Telegram Notifications (Confirmations, Cancel PINs & Check-In Alerts)

![Telegram Notifications](docs/screenshots/telegram.png)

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

## 2. Calendar Architecture & Provider Configuration (`.env`)

RoomBot uses a **local SQLite calendar** (`LocalCalendarAdapter`) paired with **one-tap `.ics` calendar invites** (`GET /api/bookings/{id}/ics`) so walk-up users can add any confirmed booking to Google Calendar, Apple Calendar, or Outlook without requiring workspace-wide OAuth or service-account setup. Because all calendar operations go through the narrow async adapter in `backend/app/providers/calendar.py` (`free_busy`, `create_event`, `update_event_end`, `delete_event`), Google Calendar API or Microsoft Graph can be plugged in later without changing any core booking or FSM code.

Copy `.env.example` to `.env` at the repository root and populate the keys you want to activate:

```env
# Voice STT (Groq Whisper large-v3-turbo with Hinglish + Indian names prompt)
STT_PROVIDER=groq_whisper
GROQ_API_KEY=...

# Intent Extraction (Groq default, Gemini Flash optional)
LLM_PROVIDER=groq
GEMINI_API_KEY=

# TTS (browser speechSynthesis by default; optional Sarvam Bulbul)
TTS_PROVIDER=browser
SARVAM_API_KEY=

# Notifications (Telegram Bot API or console logger)
NOTIFY_PROVIDER=telegram
TELEGRAM_BOT_TOKEN=...
TELEGRAM_DEFAULT_CHAT_ID=...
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
   - **T+65s:** Booking transitions to `RELEASED`, the slot is freed immediately, release notice fires, and the kiosk banner returns to green **FREE NOW**.

---

## 4. Deploy on Render (Single Web Service)

RoomBot ships with a multi-stage `Dockerfile` where **FastAPI serves both `/api/*` and the built React app (`frontend/dist`)** on a single port, and automatically initializes & seeds `roombot.db` on cold start.

1. Create a **New Web Service** on Render connected to this repository.
2. Select **Runtime: Docker** (uses the root `Dockerfile` automatically).
3. Add these environment variables in Render:
   ```env
   TIMEZONE=Asia/Kolkata
   WORKING_HOURS=09:00-19:00
   DEFAULT_DURATION_MIN=30
   MAX_DURATION_MIN=120
   MAX_ADVANCE_DAYS=7
   CHECKIN_GRACE_MIN=10
   PROPOSAL_TTL_SEC=60
   SCHEDULER_TICK_SEC=30
   DEMO_TIME_SCALE=1
   RATE_LIMIT_PER_MIN=12

   STT_PROVIDER=groq_whisper
   LLM_PROVIDER=groq
   TTS_PROVIDER=browser
   NOTIFY_PROVIDER=telegram

   GROQ_API_KEY=<your-groq-api-key>
   TELEGRAM_BOT_TOKEN=<your-bot-token>
   TELEGRAM_DEFAULT_CHAT_ID=<your-chat-id>
   ```
4. Deploy — Render provides HTTPS out of the box, so mobile/tablet microphones work immediately at `https://<your-app>.onrender.com/kiosk/boardroom-b`.

---

## 5. Mobile Tablet Testing Over HTTPS (Local Dev)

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

## 6. Tests & Evaluation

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
- `GET /api/health` — provider config & `calendar_mode` (`local_ics`)
- `GET /api/events?limit=50` — structured `event_log` stream
- `GET /api/metrics` — SQL metrics (first-attempt parse accuracy, turns/booking, time-to-confirm, read-back catch rate, release success rate)
