from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str           # "hi" | "en" | "hinglish" | "unknown"
    confidence: float       # 0.0 - 1.0 (default 0.85 if provider omits)
    provider: str


@dataclass(frozen=True)
class Interval:
    start: datetime         # timezone-aware UTC
    end: datetime           # timezone-aware UTC
    event_id: Optional[str] = None
    summary: Optional[str] = None
