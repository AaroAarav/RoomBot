from __future__ import annotations

from typing import Any

# Canonical event_log.kind values from DESIGN.md §15.1
CANONICAL_EVENT_KINDS = frozenset({
    "session_started",
    "turn_processed",
    "stt_low_confidence",
    "stt_silence_filtered",
    "llm_parse_failed",
    "time_ambiguity_resolved",
    "booking_proposed",
    "readback_rejected",
    "booking_confirmed",
    "booking_race_lost",
    "booking_expired",
    "checkin_window_started",
    "checkin_reminder_sent",
    "booking_checked_in",
    "booking_released_noshow",
    "booking_ended_early",
    "booking_completed",
    "booking_cancelled",
    "cancel_auth_failed",
    "calendar_sync_pending",
    "provider_error",
    "person_ambiguous",
    "person_guest_fallback",
    "capacity_exceeded",
    "external_calendar_reconciled",
    "calendar_delete_failed",
    "booking_proposal_rejected",
    "session_timeout",
})

# Exact 5 observability SQL queries from DESIGN.md §15.1
METRICS_SQL = {
    "first_attempt_parse_accuracy_pct": """
        WITH first_turns AS (
            SELECT session_id, payload_json,
                   ROW_NUMBER() OVER (PARTITION BY session_id ORDER BY ts ASC) AS rn
            FROM event_log WHERE kind = 'turn_processed'
        )
        SELECT ROUND(100.0 * AVG(
            CASE WHEN json_extract(payload_json, '$.confidence') >= 0.70
                  AND json_extract(payload_json, '$.action') != 'unknown' THEN 1 ELSE 0 END
        ), 1) AS value
        FROM first_turns WHERE rn = 1;
    """,
    "avg_turns_per_booking": """
        SELECT ROUND(AVG(s.turn_count), 2) AS value
        FROM sessions s
        JOIN event_log e ON e.session_id = s.id AND e.kind = 'booking_confirmed';
    """,
    "avg_sec_to_confirmed_booking": """
        SELECT ROUND(AVG(
            (julianday(c.ts) - julianday(s.ts)) * 86400.0
        ), 1) AS value
        FROM event_log c
        JOIN event_log s ON s.session_id = c.session_id AND s.kind = 'session_started'
        WHERE c.kind = 'booking_confirmed';
    """,
    "readback_catch_rate_pct": """
        SELECT ROUND(100.0 *
            SUM(CASE WHEN kind = 'readback_rejected' THEN 1 ELSE 0 END) /
            NULLIF(SUM(CASE WHEN kind = 'booking_proposed' THEN 1 ELSE 0 END), 0)
        , 1) AS value
        FROM event_log;
    """,
    "release_success_rate_pct": """
        SELECT ROUND(100.0 * (
            COUNT(DISTINCT CASE WHEN kind = 'booking_released_noshow' THEN booking_id END) -
            COUNT(DISTINCT CASE WHEN kind = 'calendar_delete_failed' THEN booking_id END)
        ) / NULLIF(COUNT(DISTINCT CASE WHEN kind = 'booking_released_noshow' THEN booking_id END), 0), 1) AS value
        FROM event_log;
    """,
}


def compute_metrics(db) -> dict[str, Any]:
    results: dict[str, Any] = {}
    with db.connect() as conn:
        for name, sql in METRICS_SQL.items():
            row = conn.execute(sql).fetchone()
            results[name] = row["value"] if row else None
    return results
