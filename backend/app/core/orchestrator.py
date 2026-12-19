from __future__ import annotations

import base64
from datetime import datetime
from typing import Any, Optional
from zoneinfo import ZoneInfo

from app.core.availability import find_alternatives, get_merged_busy, overlaps
from app.core.booking_fsm import (
    booking_to_summary,
    cancel_booking,
    checkin_booking,
    confirm_booking,
    end_booking_early,
)
from app.core.people import resolve_person
from app.core.timeparse import format_local_time, resolve_and_validate, working_hours_bounds_utc
from app.db import fmt_utc, parse_utc
from app.schemas import BookingOption, Intent, TurnResponse


def _build_option_models(raw_options: list[dict], tz_name: str) -> list[BookingOption]:
    models: list[BookingOption] = []
    for opt in raw_options[:2]:
        s_dt = opt["start_ts"] if isinstance(opt["start_ts"], datetime) else parse_utc(opt["start_ts"])
        e_dt = opt["end_ts"] if isinstance(opt["end_ts"], datetime) else parse_utc(opt["end_ts"])
        s_local = format_local_time(s_dt, tz_name)
        e_local = format_local_time(e_dt, tz_name)
        label = f"{opt['room_name']}, {s_local}–{e_local}"
        models.append(
            BookingOption(
                id=opt["id"],
                room_id=opt["room_id"],
                room_name=opt["room_name"],
                start_ts=fmt_utc(s_dt),
                end_ts=fmt_utc(e_dt),
                label=label,
                kind=opt["kind"],
            )
        )
    return models


def _build_llm_context(session: dict, room: dict, now_utc: datetime, cfg) -> dict[str, Any]:
    tz = ZoneInfo(cfg.TIMEZONE)
    now_local = now_utc.astimezone(tz)
    ctx = session.get("context") or {}
    draft = ctx.get("draft_booking") or {
        "start_iso": None,
        "duration_min": None,
        "attendees": None,
        "person_name": None,
    }
    pending = [
        {"id": o["id"], "label": o["label"]}
        for o in (ctx.get("pending_options") or [])
    ]
    return {
        "current_datetime": now_local.isoformat(timespec="seconds"),
        "weekday": now_local.strftime("%A"),
        "timezone": cfg.TIMEZONE,
        "room": {"id": room["id"], "name": room["name"], "capacity": room["capacity"]},
        "working_hours": cfg.WORKING_HOURS,
        "lunch_window": cfg.LUNCH_WINDOW,
        "session_state": session["state"],
        "draft_booking": draft,
        "pending_options": pending,
    }


def _resolve_person_for_booking(db, spoken_name: Optional[str], context: dict, session_id: str, room_id: str, now_utc: datetime):
    """Returns (person_id, guest_name, ambiguous_candidates_or_None)."""
    if not spoken_name:
        return None, None, None
    people_rows = db.list_people()
    res = resolve_person(spoken_name, people_rows)
    if res["status"] == "matched":
        return res["person"]["id"], None, None
    if res["status"] == "ambiguous":
        if context.get("disambiguation_asked"):
            db.log_event(
                "person_guest_fallback",
                session_id=session_id,
                room_id=room_id,
                payload={"spoken_name": spoken_name},
                now_utc=now_utc,
            )
            return None, spoken_name.strip().title(), None
        db.log_event(
            "person_ambiguous",
            session_id=session_id,
            room_id=room_id,
            payload={"spoken_name": spoken_name, "count": len(res["candidates"])},
            now_utc=now_utc,
        )
        return None, None, res["candidates"]
    db.log_event(
        "person_guest_fallback",
        session_id=session_id,
        room_id=room_id,
        payload={"spoken_name": spoken_name},
        now_utc=now_utc,
    )
    return None, res["guest_name"], None


async def _compute_options(
    db,
    calendar,
    req_room: dict,
    start_utc: datetime,
    end_utc: datetime,
    attendees: Optional[int],
    cfg,
) -> list[BookingOption]:
    all_rooms = db.list_rooms(active_only=True)
    _, wh_end_utc = working_hours_bounds_utc(start_utc, cfg)
    busy_by_room: dict[str, list] = {}
    for r in all_rooms:
        busy_by_room[r["id"]] = await get_merged_busy(db, calendar, r, start_utc, wh_end_utc)
    raw = find_alternatives(
        req_room=req_room,
        all_rooms=all_rooms,
        busy_by_room=busy_by_room,
        req_start=start_utc,
        req_end=end_utc,
        attendees=attendees,
        wh_end_utc=wh_end_utc,
    )
    return _build_option_models(raw, cfg.TIMEZONE)


async def process_turn(
    *,
    db,
    calendar,
    llm_provider,
    tts_provider,
    notify_provider,
    cfg,
    room_id: str,
    transcript: str,
    now_utc: datetime,
    session_id: Optional[str] = None,
    chosen_option: Optional[str] = None,
    language_hint: Optional[str] = None,
    created_via: str = "voice",
) -> TurnResponse:
    room = db.get_room(room_id)
    if not room:
        raise KeyError("ROOM_NOT_FOUND")

    # Load or create session
    session = db.get_session(session_id) if session_id else None
    if session and (
        session["room_id"] != room_id
        or session["state"] in ("DONE", "TIMEOUT")
        or now_utc > parse_utc(session["expires_at"])
    ):
        session = None

    if session is None:
        session = db.create_session(
            room_id=room_id,
            now_utc=now_utc,
            ttl_sec=cfg.PROPOSAL_TTL_SEC,
            language=language_hint or "hinglish",
        )
        db.log_event("session_started", session_id=session["id"], room_id=room_id, now_utc=now_utc)

    context: dict[str, Any] = dict(session.get("context") or {})
    turn_count = int(session.get("turn_count") or 0) + 1
    llm_ctx = _build_llm_context(session, room, now_utc, cfg)

    # 1. Extract intent (shortcut when user tapped an option card directly)
    if chosen_option:
        intent = Intent(
            action="book",
            chosen_option=chosen_option,
            language=language_hint or session.get("language") or "hinglish",
            confidence=1.0,
        )
    else:
        try:
            raw_intent = await llm_provider.extract_intent(transcript, llm_ctx)
            intent = Intent.model_validate(raw_intent)
        except Exception as exc:
            db.log_event(
                "llm_parse_failed",
                session_id=session["id"],
                room_id=room_id,
                payload={"transcript": transcript, "err": str(exc)},
                now_utc=now_utc,
            )
            intent = Intent(
                action="unknown",
                language=language_hint or session.get("language") or "hinglish",
                confidence=0.0,
            )

    language = intent.language if intent.language != "other" else (language_hint or session.get("language") or "hinglish")
    if language not in ("hi", "en", "hinglish", "other"):
        language = "hinglish"

    db.log_event(
        "turn_processed",
        session_id=session["id"],
        room_id=room_id,
        payload={
            "transcript": transcript,
            "action": intent.action,
            "confidence": intent.confidence,
            "language": language,
        },
        now_utc=now_utc,
    )

    new_state = session["state"]
    booking_summary = None
    options_out: list[BookingOption] = []
    needs_fallback_ui = False
    facts: dict[str, Any] = {"room_name": room["name"]}

    # 2. Confidence routing (§9.4)
    if intent.confidence < 0.45 or intent.action == "unknown":
        failures = int(context.get("consecutive_failures") or 0) + 1
        context["consecutive_failures"] = failures
        db.log_event(
            "stt_low_confidence",
            session_id=session["id"],
            room_id=room_id,
            payload={"confidence": intent.confidence, "consecutive_failures": failures},
            now_utc=now_utc,
        )
        new_state = "COLLECTING"
        if failures >= 2:
            needs_fallback_ui = True
            facts = {"event": "fallback_ui", "reason": "low_confidence_twice"}
        else:
            facts = {"event": "repeat_request", "reason": "low_confidence"}
    else:
        context["consecutive_failures"] = 0

        # 3. Dispatch by state & action
        if session["state"] == "CONFIRMING" and intent.action == "deny":
            prop_id = context.pop("proposed_booking_id", None)
            if prop_id:
                db.update_booking_status(prop_id, "CANCELLED", now_utc, expected_status="PROPOSED")
                db.log_event("booking_proposal_rejected", session_id=session["id"], booking_id=prop_id, room_id=room_id, now_utc=now_utc)
                db.log_event("readback_rejected", session_id=session["id"], booking_id=prop_id, room_id=room_id, now_utc=now_utc)
            new_state = "COLLECTING"
            facts = {"event": "proposal_rejected", "room_name": room["name"]}

        elif session["state"] == "CONFIRMING" and intent.action == "confirm":
            prop_id = context.get("proposed_booking_id")
            if not prop_id:
                new_state = "COLLECTING"
                facts = {"event": "no_active_proposal"}
            else:
                # Attach person if spoken during confirmation
                if intent.person_name:
                    pid, gname, ambiguous = _resolve_person_for_booking(
                        db, intent.person_name, context, session["id"], room_id, now_utc
                    )
                    if ambiguous:
                        context["disambiguation_asked"] = True
                        new_state = "CONFIRMING"
                        facts = {
                            "event": "person_ambiguous",
                            "candidates": [c["full_name"] for c in ambiguous],
                        }
                        # Save session and reply without confirming yet
                        db.update_session(
                            session["id"],
                            state=new_state,
                            context=context,
                            language=language,
                            turn_count=turn_count,
                            now_utc=now_utc,
                            ttl_sec=cfg.PROPOSAL_TTL_SEC,
                        )
                        return await _finalize_response(
                            llm_provider, tts_provider, session["id"], transcript,
                            new_state, facts, language, booking_summary, options_out, needs_fallback_ui
                        )
                    db.update_booking_booker(prop_id, person_id=pid, guest_name=gname, now_utc=now_utc)

                try:
                    confirmed = await confirm_booking(
                        db,
                        calendar,
                        prop_id,
                        now_utc,
                        notify=notify_provider,
                        session_id=session["id"],
                    )
                    context.pop("proposed_booking_id", None)
                    context.pop("pending_options", None)
                    context.pop("draft_booking", None)
                    context.pop("disambiguation_asked", None)
                    new_state = "DONE"
                    booking_summary = booking_to_summary(confirmed, cfg.TIMEZONE, include_cancel_code=True)
                    facts = {
                        "event": "booking_confirmed",
                        "room_name": confirmed["room_name"],
                        "booker_name": confirmed["booker_name"],
                        "start_local": booking_summary.start_local,
                        "end_local": booking_summary.end_local,
                        "cancel_code": confirmed["cancel_code"],
                        "sync_state": confirmed["sync_state"],
                    }
                except ValueError as err:
                    code = str(err)
                    context.pop("proposed_booking_id", None)
                    if code == "SLOT_TAKEN_RACE":
                        old = db.get_booking(prop_id)
                        req_room = db.get_room(old["room_id"]) if old else room
                        options_out = await _compute_options(
                            db, calendar, req_room,
                            parse_utc(old["start_ts"]), parse_utc(old["end_ts"]),
                            old.get("attendees"), cfg,
                        ) if old else []
                        context["pending_options"] = [o.model_dump() for o in options_out]
                        new_state = "COLLECTING"
                        facts = {
                            "event": "slot_taken_race",
                            "options": [{"id": o.id, "label": o.label} for o in options_out],
                        }
                    else:
                        new_state = "COLLECTING"
                        facts = {"event": "proposal_expired", "room_name": room["name"]}

        elif intent.action == "check_in":
            active = db.find_current_or_upcoming_booking(room_id, now_utc, statuses=("AWAITING_CHECKIN",))
            if not active:
                new_state = "DONE"
                facts = {"event": "no_checkin_pending", "room_name": room["name"]}
            else:
                try:
                    checked = await checkin_booking(db, active["id"], now_utc, cfg, session_id=session["id"])
                    booking_summary = booking_to_summary(checked, cfg.TIMEZONE)
                    new_state = "DONE"
                    facts = {
                        "event": "checked_in",
                        "room_name": checked["room_name"],
                        "booker_name": checked["booker_name"],
                    }
                except ValueError as err:
                    new_state = "DONE"
                    facts = {"event": "checkin_failed", "reason": str(err)}

        elif intent.action == "end_early":
            active = db.find_current_or_upcoming_booking(room_id, now_utc, statuses=("CHECKED_IN",))
            if not active:
                new_state = "DONE"
                facts = {"event": "no_active_meeting", "room_name": room["name"]}
            else:
                ended = await end_booking_early(db, calendar, active["id"], now_utc, session_id=session["id"])
                booking_summary = booking_to_summary(ended, cfg.TIMEZONE)
                new_state = "DONE"
                facts = {"event": "ended_early", "room_name": ended["room_name"]}

        elif intent.action == "cancel":
            active = db.find_current_or_upcoming_booking(
                room_id, now_utc, statuses=("AWAITING_CHECKIN", "CONFIRMED")
            )
            if not active:
                new_state = "DONE"
                facts = {"event": "no_booking_to_cancel", "room_name": room["name"]}
            elif not intent.cancel_code:
                new_state = "COLLECTING"
                facts = {"event": "cancel_needs_pin", "room_name": room["name"]}
            else:
                try:
                    cancelled = await cancel_booking(
                        db, calendar, active["id"], intent.cancel_code, now_utc,
                        notify=notify_provider, session_id=session["id"],
                    )
                    booking_summary = booking_to_summary(cancelled, cfg.TIMEZONE)
                    new_state = "DONE"
                    facts = {"event": "booking_cancelled", "room_name": cancelled["room_name"]}
                except PermissionError:
                    new_state = "COLLECTING"
                    facts = {"event": "cancel_invalid_pin", "room_name": room["name"]}

        elif intent.action == "ask_status":
            active = db.find_current_or_upcoming_booking(room_id, now_utc)
            new_state = "DONE"
            if active and parse_utc(active["start_ts"]) <= now_utc < parse_utc(active["end_ts"]):
                booking_summary = booking_to_summary(active, cfg.TIMEZONE)
                facts = {
                    "event": "status_busy",
                    "room_name": room["name"],
                    "booker_name": active["booker_name"],
                    "end_local": booking_summary.end_local,
                }
            elif active:
                booking_summary = booking_to_summary(active, cfg.TIMEZONE)
                facts = {
                    "event": "status_free_until",
                    "room_name": room["name"],
                    "next_start_local": booking_summary.start_local,
                }
            else:
                facts = {"event": "status_free", "room_name": room["name"]}

        else:
            # Booking / find_room flow (also handles time correction during CONFIRMING)
            if session["state"] == "CONFIRMING" and context.get("proposed_booking_id"):
                old_prop = context.pop("proposed_booking_id")
                db.update_booking_status(old_prop, "CANCELLED", now_utc, expected_status="PROPOSED")
                db.log_event("readback_rejected", session_id=session["id"], booking_id=old_prop, room_id=room_id, now_utc=now_utc)

            draft = dict(context.get("draft_booking") or {})
            if intent.start_iso is not None:
                draft["start_iso"] = intent.start_iso
            if intent.duration_min is not None:
                draft["duration_min"] = intent.duration_min
            if intent.attendees is not None:
                draft["attendees"] = intent.attendees
            if intent.person_name is not None:
                draft["person_name"] = intent.person_name
            context["draft_booking"] = draft

            target_room = room
            start_utc = None
            end_utc = None
            validation_error = None

            # Option selection shortcut
            opt_choice = intent.chosen_option
            pending_opts = context.get("pending_options") or []
            if opt_choice and pending_opts:
                matched_opt = next((o for o in pending_opts if o["id"] == opt_choice), None)
                if matched_opt:
                    target_room = db.get_room(matched_opt["room_id"]) or room
                    start_utc = parse_utc(matched_opt["start_ts"])
                    end_utc = parse_utc(matched_opt["end_ts"])
                    context.pop("pending_options", None)

            if start_utc is None:
                try:
                    start_utc, end_utc, _warnings = resolve_and_validate(
                        draft.get("start_iso"), draft.get("duration_min"), now_utc, cfg
                    )
                except ValueError as err:
                    validation_error = str(err)

            if validation_error:
                new_state = "COLLECTING"
                facts = {
                    "event": "validation_error",
                    "code": validation_error,
                    "working_hours": cfg.WORKING_HOURS,
                    "max_duration_min": cfg.MAX_DURATION_MIN,
                    "max_advance_days": cfg.MAX_ADVANCE_DAYS,
                }
            else:
                attendees = draft.get("attendees")
                if attendees and attendees > target_room["capacity"]:
                    db.log_event(
                        "capacity_exceeded",
                        session_id=session["id"],
                        room_id=target_room["id"],
                        payload={"attendees": attendees, "capacity": target_room["capacity"]},
                        now_utc=now_utc,
                    )
                    options_out = await _compute_options(db, calendar, target_room, start_utc, end_utc, attendees, cfg)
                    context["pending_options"] = [o.model_dump() for o in options_out]
                    new_state = "COLLECTING"
                    facts = {
                        "event": "capacity_exceeded",
                        "room_name": target_room["name"],
                        "capacity": target_room["capacity"],
                        "attendees": attendees,
                        "options": [{"id": o.id, "label": o.label} for o in options_out],
                    }
                else:
                    busy = await get_merged_busy(db, calendar, target_room, start_utc, end_utc)
                    if overlaps(start_utc, end_utc, busy):
                        options_out = await _compute_options(db, calendar, target_room, start_utc, end_utc, attendees, cfg)
                        context["pending_options"] = [o.model_dump() for o in options_out]
                        new_state = "COLLECTING"
                        facts = {
                            "event": "slot_conflict",
                            "room_name": target_room["name"],
                            "start_local": format_local_time(start_utc, cfg.TIMEZONE),
                            "end_local": format_local_time(end_utc, cfg.TIMEZONE),
                            "options": [{"id": o.id, "label": o.label} for o in options_out],
                        }
                    else:
                        # Slot is free -> resolve person (if provided) and create PROPOSED booking
                        pid, gname, ambiguous = _resolve_person_for_booking(
                            db, draft.get("person_name"), context, session["id"], target_room["id"], now_utc
                        )
                        if ambiguous:
                            context["disambiguation_asked"] = True
                            new_state = "COLLECTING"
                            facts = {
                                "event": "person_ambiguous",
                                "candidates": [c["full_name"] for c in ambiguous],
                            }
                        else:
                            if intent.ambiguity_reason or (0.45 <= intent.confidence < 0.70):
                                db.log_event(
                                    "time_ambiguity_resolved",
                                    session_id=session["id"],
                                    room_id=target_room["id"],
                                    payload={"reason": intent.ambiguity_reason, "confidence": intent.confidence},
                                    now_utc=now_utc,
                                )
                            prop = db.create_proposed_booking(
                                room_id=target_room["id"],
                                start_utc=start_utc,
                                end_utc=end_utc,
                                now_utc=now_utc,
                                ttl_sec=cfg.PROPOSAL_TTL_SEC,
                                person_id=pid,
                                guest_name=gname,
                                attendees=attendees,
                                created_via=created_via,
                            )
                            db.log_event(
                                "booking_proposed",
                                session_id=session["id"],
                                booking_id=prop["id"],
                                room_id=target_room["id"],
                                now_utc=now_utc,
                            )
                            context["proposed_booking_id"] = prop["id"]
                            context.pop("pending_options", None)
                            new_state = "CONFIRMING"
                            booking_summary = booking_to_summary(prop, cfg.TIMEZONE)
                            facts = {
                                "event": "booking_proposed",
                                "room_name": prop["room_name"],
                                "start_local": booking_summary.start_local,
                                "end_local": booking_summary.end_local,
                                "needs_name": pid is None and gname is None,
                                "clarify": bool(intent.ambiguity_reason or intent.confidence < 0.70),
                            }

    db.update_session(
        session["id"],
        state=new_state,
        context=context,
        language=language,
        turn_count=turn_count,
        now_utc=now_utc,
        ttl_sec=cfg.PROPOSAL_TTL_SEC,
    )

    return await _finalize_response(
        llm_provider,
        tts_provider,
        session["id"],
        transcript,
        new_state,
        facts,
        language,
        booking_summary,
        options_out,
        needs_fallback_ui,
    )


async def _finalize_response(
    llm_provider,
    tts_provider,
    session_id: str,
    transcript: str,
    state: str,
    facts: dict[str, Any],
    language: str,
    booking_summary,
    options_out: list[BookingOption],
    needs_fallback_ui: bool,
) -> TurnResponse:
    reply_text = await llm_provider.phrase_reply(state, facts, language)
    reply_audio_b64: Optional[str] = None
    reply_audio_mime: Optional[str] = None
    if tts_provider is not None:
        try:
            synthesized = await tts_provider.synthesize(reply_text, language)
            if synthesized and synthesized[0]:
                audio_bytes, mime = synthesized
                reply_audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
                reply_audio_mime = mime
        except Exception:
            pass

    return TurnResponse(
        session_id=session_id,
        transcript=transcript,
        reply_text=reply_text,
        reply_audio_b64=reply_audio_b64,
        reply_audio_mime=reply_audio_mime,
        language=language,
        state=state,
        booking=booking_summary,
        options=options_out[:2],
        needs_fallback_ui=needs_fallback_ui,
    )
