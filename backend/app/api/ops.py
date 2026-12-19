from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Query, Request

from app.logging import compute_metrics

router = APIRouter(prefix="/api", tags=["ops"])


@router.get("/events")
async def get_events(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    room_id: Optional[str] = Query(default=None),
    kind: Optional[str] = Query(default=None),
):
    db = request.app.state.db
    events = db.list_events(limit=limit, room_id=room_id, kind=kind)
    return {"events": events}


@router.get("/metrics")
async def get_metrics(request: Request):
    db = request.app.state.db
    return {"metrics": compute_metrics(db)}


@router.get("/health")
async def get_health(request: Request):
    db = request.app.state.db
    cfg = request.app.state.cfg
    return {
        "status": "ok",
        "calendar_mode": cfg.CALENDAR_MODE,
        "stt_provider": cfg.STT_PROVIDER,
        "llm_provider": cfg.LLM_PROVIDER,
        "tts_provider": cfg.TTS_PROVIDER,
        "demo_time_scale": cfg.DEMO_TIME_SCALE,
        "pending_sync_count": db.count_pending_sync(),
    }
