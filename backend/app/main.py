from __future__ import annotations

import asyncio
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
import time
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import bookings, ops, rooms, turn
from app.config import Settings, get_settings
from app.db import Database
from app.providers import calendar as calendar_mod
from app.providers import llm as llm_mod
from app.providers import notify as notify_mod
from app.providers import stt as stt_mod
from app.providers import tts as tts_mod
from app.scheduler import run_scheduler_loop


class TokenBucketRateLimiter:
    """In-memory per-IP sliding-window rate limiter for /api/turn endpoints."""

    def __init__(self, max_per_min: int = 12):
        self.max_per_min = max_per_min
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        if self.max_per_min <= 0:
            return True
        now = time.monotonic()
        window = self._hits[key]
        while window and now - window[0] > 60.0:
            window.popleft()
        if len(window) >= self.max_per_min:
            return False
        window.append(now)
        return True


def create_app(
    *,
    cfg: Optional[Settings] = None,
    db: Optional[Database] = None,
    calendar_provider=None,
    stt_provider=None,
    llm_provider=None,
    tts_provider=None,
    notify_provider=None,
    start_scheduler: bool = True,
) -> FastAPI:
    cfg = cfg or get_settings()

    if db is None:
        db_path = Path(cfg.DATABASE_PATH)
        if not db_path.is_absolute():
            backend_dir = Path(__file__).resolve().parents[1]
            db_path = (backend_dir / db_path).resolve()
        db = Database(db_path)

    calendar_adapter = calendar_provider or calendar_mod.build_calendar_adapter(cfg, db)
    stt_adapter = stt_provider or stt_mod
    llm_adapter = llm_provider or llm_mod
    tts_adapter = tts_provider or tts_mod
    notify_adapter = notify_provider or notify_mod

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Idempotent schema init + seed for ephemeral filesystems (e.g. Render free tier)
        app.state.db.init_schema()
        app.state.db.seed_if_empty()

        stop_event = asyncio.Event()
        task = None
        if start_scheduler:
            task = asyncio.create_task(
                run_scheduler_loop(app.state.db, app.state.calendar, app.state.notify, app.state.cfg, stop_event)
            )
        try:
            yield
        finally:
            stop_event.set()
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    app = FastAPI(title="RoomBot API", version="1.0.0", lifespan=lifespan)

    app.state.cfg = cfg
    app.state.db = db
    app.state.calendar = calendar_adapter
    app.state.stt = stt_adapter
    app.state.llm = llm_adapter
    app.state.tts = tts_adapter
    app.state.notify = notify_adapter
    app.state.rate_limiter = TokenBucketRateLimiter(cfg.RATE_LIMIT_PER_MIN)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def rate_limit_middleware(request: Request, call_next):
        if request.url.path in ("/api/turn", "/api/turn/text") and request.method == "POST":
            client_ip = request.client.host if request.client else "unknown"
            if not request.app.state.rate_limiter.allow(client_ip):
                return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded"})
        return await call_next(request)

    app.include_router(rooms.router)
    app.include_router(bookings.router)
    app.include_router(turn.router)
    app.include_router(ops.router)

    # Serve built React SPA from ../frontend/dist when present (single-service Render deploy)
    frontend_dist = (Path(__file__).resolve().parents[2] / "frontend" / "dist").resolve()
    if frontend_dist.exists() and (frontend_dist / "index.html").exists():
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path == "api" or full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "Not found"})
            candidate = (frontend_dist / full_path).resolve()
            if full_path and candidate.is_file() and frontend_dist in candidate.parents:
                return FileResponse(str(candidate))
            return FileResponse(str(frontend_dist / "index.html"))

    return app


app = create_app()
