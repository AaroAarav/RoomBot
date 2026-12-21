from __future__ import annotations

from datetime import datetime, timedelta
import json
import logging
from pathlib import Path
import re
from typing import Any

import httpx
from pydantic import ValidationError

from app.config import get_settings
from app.schemas import Intent

logger = logging.getLogger("roombot.llm")

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"
INTENT_PROMPT_TEMPLATE = (PROMPTS_DIR / "intent_v1.txt").read_text(encoding="utf-8")
REPLY_PROMPT_TEMPLATE = (PROMPTS_DIR / "reply_v1.txt").read_text(encoding="utf-8")


def _strip_fences(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


async def _call_gemini(system_prompt: str, user_prompt: str, api_key: str, *, json_mode: bool = False) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key.strip()}"
    gen_config: dict[str, Any] = {"temperature": 0.1}
    if json_mode:
        gen_config["responseMimeType"] = "application/json"
    body = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": gen_config,
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(url, json=body)
        resp.raise_for_status()
        data = resp.json()
    return data["candidates"][0]["content"]["parts"][0]["text"]


async def _call_groq(system_prompt: str, user_prompt: str, api_key: str, *, json_mode: bool = False) -> str:
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key.strip()}"}
    models_to_try = ("openai/gpt-oss-20b", "openai/gpt-oss-120b", "llama-3.3-70b-versatile")
    last_err: Exception | None = None
    async with httpx.AsyncClient(timeout=15.0) as client:
        for model_id in models_to_try:
            body: dict[str, Any] = {
                "model": model_id,
                "temperature": 0.1,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            try:
                resp = await client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"]
            except Exception as exc:
                last_err = exc
                logger.warning("Groq model %s failed: %s", model_id, exc)
                continue
    raise last_err or RuntimeError("All Groq models failed")


async def _call_llm_with_fallback(system_prompt: str, user_prompt: str, *, json_mode: bool = False) -> str | None:
    cfg = get_settings()
    provider = cfg.LLM_PROVIDER.lower()

    order = []
    if provider == "gemini_flash":
        if cfg.GEMINI_API_KEY:
            order.append(("gemini", cfg.GEMINI_API_KEY))
        if cfg.GROQ_API_KEY:
            order.append(("groq", cfg.GROQ_API_KEY))
    elif provider == "groq":
        if cfg.GROQ_API_KEY:
            order.append(("groq", cfg.GROQ_API_KEY))
        if cfg.GEMINI_API_KEY:
            order.append(("gemini", cfg.GEMINI_API_KEY))

    for name, key in order:
        try:
            if name == "gemini":
                return await _call_gemini(system_prompt, user_prompt, key, json_mode=json_mode)
            return await _call_groq(system_prompt, user_prompt, key, json_mode=json_mode)
        except Exception as exc:
            logger.warning("LLM provider %s failed: %s", name, exc)
            continue
    return None


def _heuristic_extract_intent(transcript: str, context: dict) -> dict:
    """Deterministic local fallback parser when no LLM API key is configured."""
    text = (transcript or "").strip()
    lower = text.lower()
    now_local = datetime.fromisoformat(context["current_datetime"])
    state = context.get("session_state", "GREETING")
    pending = context.get("pending_options") or []

    lang = "en"
    if any("\u0900" <= ch <= "\u097F" for ch in text):
        lang = "hi"
    elif any(w in lower for w in ("abhi", "baje", "ghanta", "ghante", "karo", "haan", "nahi", "log", "pehla", "doosra", "khatam")):
        lang = "hinglish"

    # Extract 4-digit cancel code if present
    pin_match = re.search(r"\b(\d{4})\b", text)
    cancel_code = pin_match.group(1) if pin_match else None

    # Confirm / deny in CONFIRMING state
    if state == "CONFIRMING":
        if any(w in lower for w in ("nahi", "no", "galat", "cancel", "wrong")):
            return Intent(action="deny", language=lang, confidence=0.92).model_dump()
        if any(w in lower for w in ("haan", "yes", "ok", "okay", "confirm", "theek", "book kar")):
            # Try to extract name after comma or "naam"
            person = _extract_name(text)
            return Intent(action="confirm", person_name=person, language=lang, confidence=0.95).model_dump()

    # Option selection when pending_options exist
    if pending:
        if any(w in lower for w in ("opt1", "option 1", "pehla", "pehle", "first", "1st")):
            return Intent(action="book", chosen_option="opt1", language=lang, confidence=0.94).model_dump()
        if any(w in lower for w in ("opt2", "option 2", "doosra", "dusra", "second", "2nd")):
            return Intent(action="book", chosen_option="opt2", language=lang, confidence=0.94).model_dump()

    # Check-in / End early / Cancel / Status
    if any(w in lower for w in ("check in", "check-in", "checkin", "checking in", "here")):
        return Intent(action="check_in", person_name=_extract_name(text), language=lang, confidence=0.95).model_dump()
    if any(w in lower for w in ("end early", "khatam", "ho gaya", "free kar", "finish", "done with room")):
        return Intent(action="end_early", language=lang, confidence=0.95).model_dump()
    if "cancel" in lower:
        return Intent(action="cancel", cancel_code=cancel_code, language=lang, confidence=0.95).model_dump()
    if any(w in lower for w in ("free hai", "available", "status", "who booked", "is it free")):
        return Intent(action="ask_status", language=lang, confidence=0.90).model_dump()

    # Booking intent
    start_iso = None
    duration_min = None
    attendees = None

    # Explicit ISO timestamp (e.g. from TimePickerFallback: "Book 2026-12-21T14:30:00+05:30 for 30 min, Priya")
    iso_m = re.search(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:[+-]\d{2}:\d{2}|Z)?)", text)
    if iso_m:
        start_iso = iso_m.group(1)
    elif any(w in lower for w in ("abhi", "now", "right now")):
        start_iso = now_local.isoformat(timespec="seconds")
    else:
        # HH:MM or H am/pm pattern (e.g. "3 pm", "at 3", "14:30", "3:30 pm")
        hm = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)\b", lower)
        if not hm:
            hm = re.search(r"\b(\d{1,2}):(\d{2})\b", lower)
        if hm:
            h = int(hm.group(1))
            m = int(hm.group(2)) if hm.group(2) else 0
            ap = (hm.group(3) or "").replace(".", "") if hm.lastindex and hm.lastindex >= 3 else ""
            if ap == "pm" and h < 12:
                h += 12
            elif ap == "am" and h == 12:
                h = 0
            elif not ap and h < 9:
                h += 12
            dt = now_local.replace(hour=h, minute=m, second=0, microsecond=0)
            if "kal" in lower or "tomorrow" in lower:
                dt += timedelta(days=1)
            start_iso = dt.isoformat(timespec="seconds")

    # Duration
    dur_m = re.search(r"\b(\d{1,3})\s*(?:min|mins|minute|minutes|m)\b", lower)
    if dur_m:
        duration_min = int(dur_m.group(1))
    elif any(w in lower for w in ("ek ghant", "1 hour", "1 hr", "an hour")):
        duration_min = 60
    elif any(w in lower for w in ("aadha ghant", "half hour", "half an hour")):
        duration_min = 30
    elif any(w in lower for w in ("derh ghant", "1.5 hour")):
        duration_min = 90

    # Attendees
    att_m = re.search(r"\b(\d{1,2})\s*(?:log|people|persons|ppl)\b", lower)
    if att_m:
        attendees = int(att_m.group(1))

    if start_iso or duration_min or attendees or any(w in lower for w in ("book", "room", "chahiye")):
        return Intent(
            action="book",
            attendees=attendees,
            start_iso=start_iso,
            duration_min=duration_min,
            person_name=_extract_name(text),
            language=lang,
            confidence=0.90 if start_iso else 0.75,
        ).model_dump()

    return Intent(action="unknown", language=lang, confidence=0.2).model_dump()


def _extract_name(text: str) -> str | None:
    # Look for "naam X", "I am X", "name is X", or trailing ", Name"
    m = re.search(r"(?:naam|name is|i am|this is|for)\s+([A-Za-z][A-Za-z\s]{1,25}?)(?:\s+hai|\s*$|,)", text, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    if "," in text:
        tail = text.rsplit(",", 1)[-1].strip()
        if tail and len(tail.split()) <= 3 and not re.search(r"\d", tail):
            low = tail.lower()
            if low not in ("haan", "yes", "ok", "confirm", "book kar do", "abhi se"):
                return tail
    return None


def _template_phrase_reply(state: str, facts: dict, language: str) -> str:
    ev = facts.get("event", "")
    is_en = language == "en"

    if ev == "booking_proposed":
        room = facts.get("room_name", "Room")
        s, e = facts.get("start_local", ""), facts.get("end_local", "")
        if is_en:
            ask = "Say your name to confirm?" if facts.get("needs_name") else "Confirm booking?"
            return f"{room} is free from {s} to {e}. {ask}"
        ask = "Naam bataiye aur confirm kariye?" if facts.get("needs_name") else "Confirm karun?"
        return f"{room} {s} se {e} tak free hai. {ask}"

    if ev == "booking_confirmed":
        room = facts.get("room_name", "Room")
        s, e = facts.get("start_local", ""), facts.get("end_local", "")
        pin = facts.get("cancel_code", "")
        if facts.get("sync_state") == "pending_sync":
            if is_en:
                return f"Calendar is slow; {room} saved locally for {s} to {e}. PIN {pin}."
            return f"Calendar slow hai, {room} locally save ho gaya {s} se {e}. Cancel PIN {pin}."
        if is_en:
            return f"Booked {room} from {s} to {e}. Your cancel PIN is {pin}."
        return f"{room} {s} se {e} book ho gaya. Cancel PIN {pin} hai."

    if ev in ("slot_conflict", "capacity_exceeded", "slot_taken_race"):
        opts = facts.get("options") or []
        if not opts:
            return "No free slots left today." if is_en else "Aaj koi free slot nahi bacha."
        parts = [f"Option {i + 1}: {o['label']}" for i, o in enumerate(opts[:2])]
        joined = ". ".join(parts)
        if ev == "capacity_exceeded":
            cap = facts.get("capacity")
            return (
                f"This room fits {cap}. {joined}."
                if is_en
                else f"Is room mein {cap} log aa sakte hain. {joined}."
            )
        if ev == "slot_taken_race":
            return (
                f"That slot was just taken. {joined}."
                if is_en
                else f"Yeh slot abhi book ho gaya. {joined}."
            )
        return f"Slot busy. {joined}." if is_en else f"Yeh slot busy hai. {joined}."

    if ev == "repeat_request":
        return "Didn't catch that, please repeat." if is_en else "Samajh nahi aaya, dobara boliye?"

    if ev == "fallback_ui":
        return "Please pick a time on screen." if is_en else "Samajh nahi aaya, screen se time select karein."

    if ev == "person_ambiguous":
        cands = ", ".join(facts.get("candidates") or [])
        return (
            f"Multiple matches ({cands}) — surname or team?"
            if is_en
            else f"Do log mile ({cands}) — surname ya team batayein?"
        )

    if ev == "proposal_rejected":
        return "Okay, cancelled proposal. What time do you want?" if is_en else "Theek hai, kaunsa time chahiye?"

    if ev == "proposal_expired":
        return "Proposal expired. Please say the time again." if is_en else "Time out ho gaya, dobara boliye."

    if ev == "checked_in":
        return f"Checked in to {facts.get('room_name')}. Enjoy your meeting!" if is_en else f"{facts.get('room_name')} mein check-in ho gaya."

    if ev == "no_checkin_pending":
        return "No check-in pending for this room." if is_en else "Abhi koi check-in pending nahi hai."

    if ev == "ended_early":
        return f"Meeting ended. {facts.get('room_name')} is free now." if is_en else f"Meeting khatam. {facts.get('room_name')} ab free hai."

    if ev == "no_active_meeting":
        return "No active checked-in meeting right now." if is_en else "Abhi koi active meeting nahi chal rahi."

    if ev == "cancel_needs_pin":
        return "Please say or enter your 4-digit cancel PIN." if is_en else "Cancel karne ke liye 4-digit PIN bataiye."

    if ev == "cancel_invalid_pin":
        return "Wrong cancel PIN. Please try again." if is_en else "Galat PIN hai, dobara try karein."

    if ev == "booking_cancelled":
        return f"Booking cancelled for {facts.get('room_name')}." if is_en else f"{facts.get('room_name')} ki booking cancel ho gayi."

    if ev == "no_booking_to_cancel":
        return "No active booking to cancel." if is_en else "Cancel karne ke liye koi booking nahi hai."

    if ev == "status_free":
        return f"{facts.get('room_name')} is free now." if is_en else f"{facts.get('room_name')} abhi free hai."

    if ev == "status_free_until":
        return (
            f"{facts.get('room_name')} is free until {facts.get('next_start_local')}."
            if is_en
            else f"{facts.get('room_name')} {facts.get('next_start_local')} tak free hai."
        )

    if ev == "status_busy":
        return (
            f"{facts.get('room_name')} is booked until {facts.get('end_local')}."
            if is_en
            else f"{facts.get('room_name')} {facts.get('end_local')} tak booked hai."
        )

    if ev == "validation_error":
        code = facts.get("code")
        if code == "MISSING_START_TIME":
            return "What time would you like to book?" if is_en else "Kitne baje ke liye book karna hai?"
        if code == "IN_THE_PAST":
            return "That time has passed. Did you mean tomorrow?" if is_en else "Yeh time nikal gaya. Kya kal ke liye book karun?"
        if code == "DURATION_TOO_SHORT":
            return "Minimum booking is 15 minutes." if is_en else "Kam se kam 15 minute ki booking hoti hai."
        if code == "DURATION_TOO_LONG":
            return f"Maximum booking is {facts.get('max_duration_min', 120)} minutes." if is_en else f"Zyada se zyada {facts.get('max_duration_min', 120)} minute book kar sakte hain."
        if code == "OUTSIDE_WORKING_HOURS":
            return f"Bookings are allowed between {facts.get('working_hours', '09:00-19:00')}." if is_en else f"Booking sirf {facts.get('working_hours', '09:00-19:00')} ke beech ho sakti hai."
        if code == "BEYOND_ADVANCE_WINDOW":
            return f"You can book up to {facts.get('max_advance_days', 7)} days ahead." if is_en else f"Sirf {facts.get('max_advance_days', 7)} din advance book kar sakte hain."

    return "How can I help you?" if is_en else "Main aapki kya madad kar sakta hoon?"


async def extract_intent(transcript: str, context: dict) -> dict:
    """Extract Intent JSON using configured LLM (Gemini/Groq) with 1 Pydantic repair retry."""
    system_prompt = INTENT_PROMPT_TEMPLATE.replace("{{CONTEXT_JSON}}", json.dumps(context, ensure_ascii=False))
    user_prompt = f'User: "{transcript}"'

    raw = await _call_llm_with_fallback(system_prompt, user_prompt, json_mode=True)
    if raw is None:
        return _heuristic_extract_intent(transcript, context)

    cleaned = _strip_fences(raw)
    try:
        return Intent.model_validate_json(cleaned).model_dump()
    except ValidationError as err:
        # Retry ONCE with repair prompt appending exact Pydantic error (§9.4)
        repair_prompt = (
            f"Your previous JSON was invalid:\n{cleaned}\n\n"
            f"Validation error:\n{err}\n\n"
            f'Return ONLY a single valid JSON object matching the schema for User: "{transcript}"'
        )
        raw_retry = await _call_llm_with_fallback(system_prompt, repair_prompt, json_mode=True)
        if raw_retry is not None:
            try:
                return Intent.model_validate_json(_strip_fences(raw_retry)).model_dump()
            except ValidationError:
                pass
        return Intent(action="unknown", confidence=0.0).model_dump()


STANDARD_TEMPLATE_EVENTS = frozenset({
    "booking_proposed",
    "booking_confirmed",
    "slot_conflict",
    "capacity_exceeded",
    "slot_taken_race",
    "repeat_request",
    "fallback_ui",
    "person_ambiguous",
    "proposal_rejected",
    "proposal_expired",
    "checked_in",
    "no_checkin_pending",
    "ended_early",
    "no_active_meeting",
    "cancel_needs_pin",
    "cancel_invalid_pin",
    "booking_cancelled",
    "no_booking_to_cancel",
    "status_free",
    "status_free_until",
    "status_busy",
    "validation_error",
})


async def phrase_reply(state: str, facts: dict, language: str) -> str:
    """Use deterministic templates for all standard states to cut voice latency;
    fall back to LLM phrasing only for unusual freeform replies."""
    ev = (facts or {}).get("event", "")
    if ev in STANDARD_TEMPLATE_EVENTS or state in ("CONFIRMING", "DONE", "OPTIONS", "CHECKIN", "COMPLETED", "CANCELLED"):
        return _template_phrase_reply(state, facts, language)

    prompt = (
        REPLY_PROMPT_TEMPLATE
        .replace("{{STATE}}", state)
        .replace("{{LANGUAGE}}", language)
        .replace("{{FACTS_JSON}}", json.dumps(facts, ensure_ascii=False))
    )
    raw = await _call_llm_with_fallback(prompt, "Generate the single spoken reply now.", json_mode=False)
    if raw:
        cleaned = raw.strip().strip('"').strip("'")
        if cleaned:
            return cleaned
    return _template_phrase_reply(state, facts, language)
