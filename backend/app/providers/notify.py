from __future__ import annotations

import logging
import httpx

from app.config import get_settings

logger = logging.getLogger("roombot.notify")


async def send(person: dict, message: str) -> bool:
    """Send notification via Telegram Bot API or console logger fallback."""
    cfg = get_settings()
    provider = cfg.NOTIFY_PROVIDER.lower()
    name = (person or {}).get("full_name") or (person or {}).get("guest_name") or "Guest"
    chat_id = (person or {}).get("telegram_chat_id") or cfg.TELEGRAM_DEFAULT_CHAT_ID

    if provider == "telegram" and cfg.TELEGRAM_BOT_TOKEN and chat_id:
        url = f"https://api.telegram.org/bot{cfg.TELEGRAM_BOT_TOKEN}/sendMessage"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, json={"chat_id": chat_id, "text": message})
                resp.raise_for_status()
            return True
        except Exception as exc:
            logger.warning("Telegram notify failed for %s: %s", name, exc)
            return False

    logger.info("[NOTIFY -> %s] %s", name, message)
    return True
