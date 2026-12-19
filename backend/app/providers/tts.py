from __future__ import annotations

import base64
from typing import Optional
import httpx

from app.config import get_settings


async def synthesize(text: str, language: str) -> tuple[Optional[bytes], Optional[str]]:
    """Returns (audio_bytes, mime_type) or (None, None) when TTS_PROVIDER=browser."""
    cfg = get_settings()
    provider = cfg.TTS_PROVIDER.lower()

    if provider == "browser" or not text.strip():
        return None, None

    if provider == "sarvam":
        if not cfg.SARVAM_API_KEY:
            return None, None
        target_lang = "hi-IN" if language in ("hi", "hinglish") else "en-IN"
        payload = {
            "inputs": [text[:300]],
            "target_language_code": target_lang,
            "speaker": "meera",
            "model": "bulbul:v1",
        }
        headers = {
            "api-subscription-key": cfg.SARVAM_API_KEY,
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post("https://api.sarvam.ai/text-to-speech", headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        audios = data.get("audios") or []
        if audios:
            return base64.b64decode(audios[0]), "audio/wav"
        return None, None

    return None, None
