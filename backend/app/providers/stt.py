from __future__ import annotations

import re
import httpx

from app.config import get_settings
from app.providers.interfaces import Transcript

HINGLISH_WHISPER_PROMPT = (
    "Meeting room booking kiosk in India. Common Hinglish and Hindi terms: "
    "paune, sava, dhai, derh, sadhe, aadha, baje, ghanta, ghante, minute, "
    "abhi se, kal, parso, lunch ke baad, log, room, Huddle A, Boardroom B, Studio C, "
    "haan, nahi, confirm, cancel, check in, meeting khatam."
)

# Known Whisper hallucination phrases on silence / corridor noise (§12 #14)
HALLUCINATION_PHRASES = frozenset({
    "thank you for watching",
    "thanks for watching",
    "thank you",
    "thanks",
    "you",
    "bye",
    "goodbye",
    "subtitles by",
    "amara.org",
    "mbc",
    "subscribe",
    "like and subscribe",
    "...",
    ".",
})


def _mime_to_ext(mime_type: str) -> str:
    m = (mime_type or "").lower()
    if "mp4" in m or "m4a" in m:
        return "mp4"
    if "wav" in m:
        return "wav"
    if "mpeg" in m or "mp3" in m:
        return "mp3"
    if "ogg" in m:
        return "ogg"
    return "webm"


def is_hallucination_or_silence(text: str) -> bool:
    cleaned = re.sub(r"[^\w\s\u0900-\u097F]", "", (text or "").strip().lower()).strip()
    if not cleaned or len(cleaned) < 2:
        return True
    if cleaned in HALLUCINATION_PHRASES:
        return True
    for phrase in ("thank you for watching", "thanks for watching", "subtitles by", "amara.org"):
        if phrase in cleaned:
            return True
    return False


def _detect_language(text: str, raw_lang: str | None = None) -> str:
    if any("\u0900" <= ch <= "\u097F" for ch in text):
        return "hi"
    hinglish_markers = (
        "baje", "ghanta", "ghante", "abhi", "kal", "parso", "paune", "sava",
        "dhai", "derh", "sadhe", "karo", "chahiye", "haan", "nahi", "log",
        "mera", "naam", "khatam", "wala",
    )
    lower = text.lower()
    if any(re.search(rf"\b{m}\b", lower) for m in hinglish_markers):
        return "hinglish"
    if raw_lang and raw_lang.lower().startswith("hi"):
        return "hinglish"
    return "en"


async def transcribe(audio_bytes: bytes, mime_type: str, lang_hint: str = "hi-IN") -> Transcript:
    cfg = get_settings()
    provider = cfg.STT_PROVIDER.lower()

    if provider == "groq_whisper":
        if not cfg.GROQ_API_KEY:
            raise RuntimeError("GROQ_API_KEY is not configured for groq_whisper STT")
        ext = _mime_to_ext(mime_type)
        files = {"file": (f"audio.{ext}", audio_bytes, mime_type)}
        data = {
            "model": "whisper-large-v3-turbo",
            "prompt": HINGLISH_WHISPER_PROMPT,
            "response_format": "verbose_json",
            "temperature": "0",
        }
        headers = {"Authorization": f"Bearer {cfg.GROQ_API_KEY}"}
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers=headers,
                data=data,
                files=files,
            )
            resp.raise_for_status()
            payload = resp.json()

        text = (payload.get("text") or "").strip()
        if is_hallucination_or_silence(text):
            return Transcript(text="", language="unknown", confidence=0.0, provider="groq_whisper")

        # Estimate confidence from avg_logprob if present
        segments = payload.get("segments") or []
        confidence = 0.85
        if segments:
            no_speech_probs = [s.get("no_speech_prob", 0.0) for s in segments]
            if max(no_speech_probs) > 0.85:
                return Transcript(text="", language="unknown", confidence=0.0, provider="groq_whisper")
            avg_lp = sum(s.get("avg_logprob", -0.3) for s in segments) / len(segments)
            confidence = max(0.1, min(0.99, round(1.0 + avg_lp * 0.4, 2)))

        lang = _detect_language(text, payload.get("language"))
        return Transcript(text=text, language=lang, confidence=confidence, provider="groq_whisper")

    if provider == "sarvam":
        if not cfg.SARVAM_API_KEY:
            raise RuntimeError("SARVAM_API_KEY is not configured for sarvam STT")
        ext = _mime_to_ext(mime_type)
        files = {"file": (f"audio.{ext}", audio_bytes, mime_type)}
        data = {"language_code": lang_hint, "model": "saarika:v2"}
        headers = {"api-subscription-key": cfg.SARVAM_API_KEY}
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                "https://api.sarvam.ai/speech-to-text",
                headers=headers,
                data=data,
                files=files,
            )
            resp.raise_for_status()
            payload = resp.json()
        text = (payload.get("transcript") or "").strip()
        if is_hallucination_or_silence(text):
            return Transcript(text="", language="unknown", confidence=0.0, provider="sarvam")
        return Transcript(text=text, language=_detect_language(text), confidence=0.85, provider="sarvam")

    raise RuntimeError(f"Unsupported STT_PROVIDER: {provider}")
