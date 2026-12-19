from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from app.core.orchestrator import process_turn
from app.db import utc_now
from app.schemas import TurnResponse, TurnTextRequest

router = APIRouter(prefix="/api", tags=["turn"])

MAX_AUDIO_BYTES = 5 * 1024 * 1024
ALLOWED_AUDIO_PREFIXES = ("audio/webm", "audio/mp4", "audio/wav", "audio/x-wav", "audio/mpeg", "audio/ogg", "video/webm")


@router.post("/turn", response_model=TurnResponse)
async def api_turn_audio(
    request: Request,
    audio: UploadFile = File(...),
    room_id: str = Form(...),
    session_id: Optional[str] = Form(default=None),
):
    db = request.app.state.db
    cfg = request.app.state.cfg
    stt = request.app.state.stt
    llm = request.app.state.llm
    tts = request.app.state.tts
    calendar = request.app.state.calendar
    notify = request.app.state.notify

    if not db.get_room(room_id):
        raise HTTPException(status_code=404, detail="Room not found")

    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio upload")
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Audio file exceeds 5 MB limit")

    mime_type = (audio.content_type or "audio/webm").lower()
    if not any(mime_type.startswith(prefix) for prefix in ALLOWED_AUDIO_PREFIXES):
        raise HTTPException(status_code=400, detail=f"Unsupported audio type: {mime_type}")

    now_utc = utc_now()
    try:
        tr = await stt.transcribe(audio_bytes, mime_type, lang_hint="hi-IN")
    except Exception as exc:
        db.log_event(
            "provider_error",
            session_id=session_id,
            room_id=room_id,
            payload={"provider": "stt", "err": str(exc)},
            now_utc=now_utc,
        )
        sess = db.get_session(session_id) if session_id else db.create_session(room_id, now_utc, ttl_sec=cfg.PROPOSAL_TTL_SEC)
        return TurnResponse(
            session_id=sess["id"],
            transcript="",
            reply_text="Voice abhi kaam nahi kar rahi, screen se time select karein.",
            language="hinglish",
            state="COLLECTING",
            needs_fallback_ui=True,
        )

    # Silence / Whisper hallucination filter (§12 #14)
    if not tr.text.strip():
        db.log_event(
            "stt_silence_filtered",
            session_id=session_id,
            room_id=room_id,
            payload={"provider": tr.provider},
            now_utc=now_utc,
        )
        sess = db.get_session(session_id) if session_id else db.create_session(room_id, now_utc, ttl_sec=cfg.PROPOSAL_TTL_SEC)
        return TurnResponse(
            session_id=sess["id"],
            transcript="",
            reply_text="Awaaz nahi aayi, button daba ke boliye.",
            language="hinglish",
            state="COLLECTING",
            needs_fallback_ui=False,
        )

    return await process_turn(
        db=db,
        calendar=calendar,
        llm_provider=llm,
        tts_provider=tts,
        notify_provider=notify,
        cfg=cfg,
        room_id=room_id,
        transcript=tr.text,
        now_utc=now_utc,
        session_id=session_id,
        language_hint=tr.language if tr.language in ("hi", "en", "hinglish") else None,
        created_via="voice",
    )


@router.post("/turn/text", response_model=TurnResponse)
async def api_turn_text(body: TurnTextRequest, request: Request):
    db = request.app.state.db
    cfg = request.app.state.cfg
    llm = request.app.state.llm
    tts = request.app.state.tts
    calendar = request.app.state.calendar
    notify = request.app.state.notify

    if not db.get_room(body.room_id):
        raise HTTPException(status_code=404, detail="Room not found")

    return await process_turn(
        db=db,
        calendar=calendar,
        llm_provider=llm,
        tts_provider=tts,
        notify_provider=notify,
        cfg=cfg,
        room_id=body.room_id,
        transcript=body.text,
        now_utc=utc_now(),
        session_id=body.session_id,
        chosen_option=body.chosen_option,
        language_hint=body.language_hint,
        created_via="touch" if body.chosen_option else "text",
    )
