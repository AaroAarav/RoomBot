# RoomBot Failure Log

Live log of real-world, integration, and user-testing failures with root causes and verified fixes.

## Template
```markdown
## [FL-XXX] Short description of failure
- **When:** YYYY-MM-DD HH:MM IST (context)
- **Expected:** ...
- **Actual:** ...
- **Root Cause:** ...
- **Fix Applied:** ...
- **Retest Result:** ...
```

---

## [FL-001] Whisper transcribed "paune teen" as "phone teen" (Design Baseline)
- **When:** 2026-12-19 (Pre-empted during design from Hinglish STT testing)
- **Expected:** `start_iso = 14:45`
- **Actual:** `action = "unknown"`, confidence `0.32`
- **Root Cause:** No domain prompt passed to Whisper STT.
- **Fix Applied:** Added Whisper `prompt` hint with Hindi time vocabulary (`paune, sava, dhai, derh, sadhe, baje, ghanta, room`) in `backend/app/providers/stt.py`.
- **Retest Result:** Ready for live verification during user testing.

## [FL-002] "This room for an hour at 3 pm." returned "What time would you like to book?"
- **When:** 2026-12-19 13:14 IST (First live voice test on `/kiosk/boardroom-b`)
- **Expected:** `start_iso = 2026-12-19T15:00:00+05:30`, `duration_min = 60`, state `CONFIRMING`
- **Actual:** `MISSING_START_TIME` ("What time would you like to book?")
- **Root Cause:** Both configured LLM calls failed silently (`GEMINI_API_KEY` returned `400 API_KEY_INVALID`, and Groq fallback `llama-3.3-70b-versatile` returned `404 model_not_found`), causing a fallback to `_heuristic_extract_intent`, whose regex only matched `HH:MM` and missed `"3 pm"`.
- **Fix Applied:** Updated Groq fallback in `backend/app/providers/llm.py` to try active Groq models (`openai/gpt-oss-20b`, `openai/gpt-oss-120b`), added warning logs on provider failures, and expanded `_heuristic_extract_intent` to parse `"3 pm"` / `"3:30 pm"` formats.
- **Retest Result:** Verified live against Groq `openai/gpt-oss-20b` and backend `/api/turn/text`.

