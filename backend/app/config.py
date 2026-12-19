from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = REPO_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Time & policy
    TIMEZONE: str = "Asia/Kolkata"
    WORKING_HOURS: str = "09:00-19:00"
    LUNCH_WINDOW: str = "13:00-14:00"
    DEFAULT_DURATION_MIN: int = 30
    MAX_DURATION_MIN: int = 120
    MAX_ADVANCE_DAYS: int = 7
    CHECKIN_GRACE_MIN: int = 10
    PROPOSAL_TTL_SEC: int = 60
    SCHEDULER_TICK_SEC: int = 30
    DEMO_TIME_SCALE: float = 1.0
    LOG_RETENTION_DAYS: int = 7
    RATE_LIMIT_PER_MIN: int = 12
    DEBUG_SAVE_AUDIO: bool = False
    DATABASE_PATH: str = "./roombot.db"

    # Providers
    CALENDAR_MODE: str = "local"  # google | local
    GOOGLE_SERVICE_ACCOUNT_JSON: str = "./secrets/service-account.json"
    STT_PROVIDER: str = "groq_whisper"  # groq_whisper | sarvam | deepgram
    LLM_PROVIDER: str = "gemini_flash"  # gemini_flash | groq | openai
    TTS_PROVIDER: str = "browser"  # browser | sarvam
    NOTIFY_PROVIDER: str = "console"  # telegram | console

    GROQ_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    SARVAM_API_KEY: str = ""
    TELEGRAM_BOT_TOKEN: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
