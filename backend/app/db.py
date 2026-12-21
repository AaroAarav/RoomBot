from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

DDL_STATEMENTS = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS rooms (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    capacity        INTEGER NOT NULL CHECK (capacity > 0),
    calendar_id     TEXT NOT NULL,
    features_json   TEXT NOT NULL DEFAULT '[]',
    active          INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

CREATE TABLE IF NOT EXISTS people (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name           TEXT NOT NULL,
    aliases_json        TEXT NOT NULL DEFAULT '[]',
    email               TEXT UNIQUE,
    telegram_chat_id    TEXT,
    team                TEXT
);

CREATE TABLE IF NOT EXISTS bookings (
    id                  TEXT PRIMARY KEY,
    room_id             TEXT NOT NULL REFERENCES rooms(id),
    person_id           INTEGER REFERENCES people(id),
    guest_name          TEXT,
    attendees           INTEGER CHECK (attendees IS NULL OR attendees > 0),
    start_ts            TEXT NOT NULL,
    end_ts              TEXT NOT NULL,
    status              TEXT NOT NULL CHECK (status IN (
                            'PROPOSED', 'CONFIRMED', 'AWAITING_CHECKIN',
                            'CHECKED_IN', 'COMPLETED', 'RELEASED',
                            'CANCELLED', 'EXPIRED'
                        )),
    cancel_code         TEXT,
    calendar_event_id   TEXT,
    sync_state          TEXT NOT NULL DEFAULT 'synced' CHECK (sync_state IN (
                            'synced', 'pending_sync', 'failed'
                        )),
    created_via         TEXT NOT NULL DEFAULT 'voice' CHECK (created_via IN (
                            'voice', 'touch', 'text', 'external_sync'
                        )),
    reminder_sent       INTEGER NOT NULL DEFAULT 0 CHECK (reminder_sent IN (0, 1)),
    proposed_expires_at TEXT,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    CHECK (end_ts > start_ts)
);

CREATE TABLE IF NOT EXISTS sessions (
    id                   TEXT PRIMARY KEY,
    room_id              TEXT NOT NULL REFERENCES rooms(id),
    state                TEXT NOT NULL CHECK (state IN (
                             'GREETING', 'COLLECTING', 'CONFIRMING', 'DONE', 'TIMEOUT'
                         )),
    context_json         TEXT NOT NULL DEFAULT '{}',
    language             TEXT NOT NULL DEFAULT 'hinglish',
    turn_count           INTEGER NOT NULL DEFAULT 0,
    expires_at           TEXT NOT NULL,
    created_at           TEXT NOT NULL,
    updated_at           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS event_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ts              TEXT NOT NULL,
    session_id      TEXT,
    booking_id      TEXT,
    room_id         TEXT,
    kind            TEXT NOT NULL,
    payload_json    TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_bookings_room_time
    ON bookings (room_id, start_ts, end_ts);
CREATE INDEX IF NOT EXISTS idx_bookings_status_start
    ON bookings (status, start_ts);
CREATE INDEX IF NOT EXISTS idx_bookings_sync_state
    ON bookings (sync_state) WHERE sync_state != 'synced';
CREATE INDEX IF NOT EXISTS idx_sessions_room_expires
    ON sessions (room_id, expires_at);
CREATE INDEX IF NOT EXISTS idx_event_log_kind_ts
    ON event_log (kind, ts);
CREATE INDEX IF NOT EXISTS idx_event_log_session
    ON event_log (session_id);
"""

ACTIVE_BOOKING_STATUSES = ("CONFIRMED", "AWAITING_CHECKIN", "CHECKED_IN")


def fmt_utc(dt: datetime) -> str:
    """Format timezone-aware datetime to normalized UTC ISO-8601 with Z suffix."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(ts: str) -> datetime:
    """Parse normalized UTC ISO-8601 string into timezone-aware UTC datetime."""
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


class Database:
    def __init__(self, db_path: str | Path = "./roombot.db"):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._persistent_conn: Optional[sqlite3.Connection] = None
        if self.db_path == ":memory:":
            self._persistent_conn = self._open_connection()
        self.init_schema()

    def _open_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @contextmanager
    def connect(self):
        if self._persistent_conn is not None:
            try:
                yield self._persistent_conn
                self._persistent_conn.commit()
            except Exception:
                self._persistent_conn.rollback()
                raise
            return

        conn = self._open_connection()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(DDL_STATEMENTS)

    def seed_if_empty(self) -> bool:
        """Idempotently seed default rooms and sample people if the rooms table is empty."""
        with self.connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM rooms").fetchone()
            if row and int(row["c"]) > 0:
                return False

            default_rooms = [
                ("huddle-a", "Huddle A", 4, "local:huddle-a", json.dumps(["tv", "whiteboard"])),
                ("boardroom-b", "Boardroom B", 8, "local:boardroom-b", json.dumps(["tv", "video_bar", "whiteboard"])),
                ("studio-c", "Studio C", 12, "local:studio-c", json.dumps(["projector", "video_bar", "whiteboard"])),
            ]
            for rid, name, cap, cal_id, feats in default_rooms:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO rooms (id, name, capacity, calendar_id, features_json, active)
                    VALUES (?, ?, ?, ?, ?, 1)
                    """,
                    (rid, name, cap, cal_id, feats),
                )

            p_row = conn.execute("SELECT COUNT(*) AS c FROM people").fetchone()
            if not p_row or int(p_row["c"]) == 0:
                default_people = [
                    ("Priya Sharma", json.dumps(["Priya S", "PS"]), "priya.sharma@roombot.local", None, "Engineering"),
                    ("Priya Menon", json.dumps(["Priya M", "PM"]), "priya.menon@roombot.local", None, "Product"),
                    ("Rohan Verma", json.dumps(["Rohan V", "RV"]), "rohan.verma@roombot.local", None, "Engineering"),
                    ("Ananya Iyer", json.dumps(["Ananya I", "Ana"]), "ananya.iyer@roombot.local", None, "Design"),
                    ("Vikram Rao", json.dumps(["Vikram R", "Vik"]), "vikram.rao@roombot.local", None, "Operations"),
                    ("Neha Gupta", json.dumps(["Neha G"]), "neha.gupta@roombot.local", None, "Marketing"),
                    ("Arjun Nair", json.dumps(["Arjun N"]), "arjun.nair@roombot.local", None, "Engineering"),
                    ("Kavya Joshi", json.dumps(["Kavya J"]), "kavya.joshi@roombot.local", None, "Product"),
                    ("Siddharth Patel", json.dumps(["Sid", "Siddharth P"]), "sid.patel@roombot.local", None, "Sales"),
                    ("Meera Kulkarni", json.dumps(["Meera K"]), "meera.kulkarni@roombot.local", None, "People"),
                ]
                for full_name, aliases, email, tg_id, team in default_people:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO people (full_name, aliases_json, email, telegram_chat_id, team)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (full_name, aliases, email, tg_id, team),
                    )
            return True

    def close(self) -> None:
        if self._persistent_conn is not None:
            self._persistent_conn.close()
            self._persistent_conn = None

    # ---- Rooms ----
    def list_rooms(self, active_only: bool = True) -> list[dict[str, Any]]:
        sql = "SELECT * FROM rooms"
        if active_only:
            sql += " WHERE active = 1"
        sql += " ORDER BY capacity ASC, name ASC"
        with self.connect() as conn:
            rows = conn.execute(sql).fetchall()
        return [self._row_to_room(r) for r in rows]

    def get_room(self, room_id: str) -> Optional[dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
        return self._row_to_room(row) if row else None

    @staticmethod
    def _row_to_room(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["features"] = json.loads(d.get("features_json") or "[]")
        return d

    # ---- People ----
    def list_people(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM people ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]

    def get_person(self, person_id: int) -> Optional[dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
        return dict(row) if row else None

    # ---- Bookings ----
    def _hydrate_booking(self, conn: sqlite3.Connection, row: Optional[sqlite3.Row]) -> Optional[dict[str, Any]]:
        if not row:
            return None
        b = dict(row)
        room = conn.execute("SELECT name, calendar_id FROM rooms WHERE id = ?", (b["room_id"],)).fetchone()
        b["room_name"] = room["name"] if room else b["room_id"]
        b["calendar_id"] = room["calendar_id"] if room else f"local:{b['room_id']}"
        person = None
        if b.get("person_id") is not None:
            p_row = conn.execute("SELECT * FROM people WHERE id = ?", (b["person_id"],)).fetchone()
            if p_row:
                person = dict(p_row)
        b["person"] = person
        b["booker_name"] = (person["full_name"] if person else None) or b.get("guest_name") or "Guest"
        return b

    def get_booking(self, booking_id: str) -> Optional[dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
            return self._hydrate_booking(conn, row)

    def create_proposed_booking(
        self,
        *,
        room_id: str,
        start_utc: datetime,
        end_utc: datetime,
        now_utc: datetime,
        ttl_sec: int = 60,
        person_id: Optional[int] = None,
        guest_name: Optional[str] = None,
        attendees: Optional[int] = None,
        created_via: str = "voice",
    ) -> dict[str, Any]:
        booking_id = str(uuid.uuid4())
        now_str = fmt_utc(now_utc)
        expires_str = fmt_utc(now_utc + timedelta(seconds=ttl_sec))
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO bookings (
                    id, room_id, person_id, guest_name, attendees,
                    start_ts, end_ts, status, sync_state, created_via,
                    reminder_sent, proposed_expires_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'PROPOSED', 'synced', ?, 0, ?, ?, ?)
                """,
                (
                    booking_id,
                    room_id,
                    person_id,
                    guest_name,
                    attendees,
                    fmt_utc(start_utc),
                    fmt_utc(end_utc),
                    created_via,
                    expires_str,
                    now_str,
                    now_str,
                ),
            )
            row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
            return self._hydrate_booking(conn, row)

    def update_booking_booker(
        self,
        booking_id: str,
        *,
        person_id: Optional[int],
        guest_name: Optional[str],
        now_utc: datetime,
    ) -> Optional[dict[str, Any]]:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE bookings
                SET person_id = ?, guest_name = ?, updated_at = ?
                WHERE id = ?
                """,
                (person_id, guest_name, fmt_utc(now_utc), booking_id),
            )
            row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
            return self._hydrate_booking(conn, row)

    def mark_confirmed(
        self,
        booking_id: str,
        cancel_code: str,
        calendar_event_id: Optional[str],
        sync_state: str,
        now_utc: datetime,
    ) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                """
                UPDATE bookings
                SET status = 'CONFIRMED',
                    cancel_code = ?,
                    calendar_event_id = ?,
                    sync_state = ?,
                    updated_at = ?
                WHERE id = ? AND status = 'PROPOSED'
                """,
                (cancel_code, calendar_event_id, sync_state, fmt_utc(now_utc), booking_id),
            )
            return cur.rowcount == 1

    def update_booking_status(
        self,
        booking_id: str,
        new_status: str,
        now_utc: datetime,
        *,
        expected_status: Optional[str] = None,
    ) -> bool:
        with self.connect() as conn:
            if expected_status is not None:
                cur = conn.execute(
                    "UPDATE bookings SET status = ?, updated_at = ? WHERE id = ? AND status = ?",
                    (new_status, fmt_utc(now_utc), booking_id, expected_status),
                )
            else:
                cur = conn.execute(
                    "UPDATE bookings SET status = ?, updated_at = ? WHERE id = ?",
                    (new_status, fmt_utc(now_utc), booking_id),
                )
            return cur.rowcount == 1

    def update_booking_end_and_complete(
        self,
        booking_id: str,
        new_end_utc: datetime,
        now_utc: datetime,
    ) -> bool:
        with self.connect() as conn:
            row = conn.execute("SELECT start_ts FROM bookings WHERE id = ?", (booking_id,)).fetchone()
            if not row:
                return False
            start_dt = parse_utc(row["start_ts"])
            effective_end = new_end_utc if new_end_utc > start_dt else start_dt + timedelta(seconds=1)
            cur = conn.execute(
                """
                UPDATE bookings
                SET end_ts = ?, status = 'COMPLETED', updated_at = ?
                WHERE id = ? AND status = 'CHECKED_IN'
                """,
                (fmt_utc(effective_end), fmt_utc(now_utc), booking_id),
            )
            return cur.rowcount == 1

    def update_booking_times(
        self,
        booking_id: str,
        start_utc: datetime,
        end_utc: datetime,
        now_utc: datetime,
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE bookings
                SET start_ts = ?, end_ts = ?, updated_at = ?
                WHERE id = ?
                """,
                (fmt_utc(start_utc), fmt_utc(end_utc), fmt_utc(now_utc), booking_id),
            )

    def update_booking_sync(
        self,
        booking_id: str,
        calendar_event_id: Optional[str],
        sync_state: str,
        now_utc: datetime,
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE bookings
                SET calendar_event_id = ?, sync_state = ?, updated_at = ?
                WHERE id = ?
                """,
                (calendar_event_id, sync_state, fmt_utc(now_utc), booking_id),
            )

    def mark_reminder_sent(self, booking_id: str) -> None:
        with self.connect() as conn:
            conn.execute("UPDATE bookings SET reminder_sent = 1 WHERE id = ?", (booking_id,))

    def list_active_bookings_for_room(
        self,
        room_id: str,
        start_utc: datetime,
        end_utc: datetime,
    ) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM bookings
                WHERE room_id = ?
                  AND status IN ('CONFIRMED', 'AWAITING_CHECKIN', 'CHECKED_IN')
                  AND start_ts < ?
                  AND end_ts > ?
                ORDER BY start_ts ASC
                """,
                (room_id, fmt_utc(end_utc), fmt_utc(start_utc)),
            ).fetchall()
            return [self._hydrate_booking(conn, r) for r in rows]

    def find_current_or_upcoming_booking(
        self,
        room_id: str,
        now_utc: datetime,
        statuses: tuple[str, ...] = ACTIVE_BOOKING_STATUSES,
    ) -> Optional[dict[str, Any]]:
        placeholders = ",".join("?" for _ in statuses)
        with self.connect() as conn:
            row = conn.execute(
                f"""
                SELECT * FROM bookings
                WHERE room_id = ?
                  AND status IN ({placeholders})
                  AND end_ts > ?
                ORDER BY start_ts ASC
                LIMIT 1
                """,
                (room_id, *statuses, fmt_utc(now_utc)),
            ).fetchone()
            return self._hydrate_booking(conn, row)

    # ---- Scheduler queries ----
    def find_expired_proposals(self, now_utc: datetime) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM bookings
                WHERE status = 'PROPOSED'
                  AND proposed_expires_at IS NOT NULL
                  AND proposed_expires_at < ?
                """,
                (fmt_utc(now_utc),),
            ).fetchall()
            return [self._hydrate_booking(conn, r) for r in rows]

    def find_bookings_to_start_checkin(self, now_utc: datetime) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM bookings
                WHERE status = 'CONFIRMED'
                  AND start_ts <= ?
                """,
                (fmt_utc(now_utc),),
            ).fetchall()
            return [self._hydrate_booking(conn, r) for r in rows]

    def find_awaiting_checkin(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM bookings WHERE status = 'AWAITING_CHECKIN'"
            ).fetchall()
            return [self._hydrate_booking(conn, r) for r in rows]

    def find_finished_checked_in(self, now_utc: datetime) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM bookings
                WHERE status = 'CHECKED_IN'
                  AND end_ts <= ?
                """,
                (fmt_utc(now_utc),),
            ).fetchall()
            return [self._hydrate_booking(conn, r) for r in rows]

    def find_pending_sync(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM bookings
                WHERE sync_state = 'pending_sync'
                  AND status IN ('CONFIRMED', 'AWAITING_CHECKIN', 'CHECKED_IN')
                """
            ).fetchall()
            return [self._hydrate_booking(conn, r) for r in rows]

    def count_pending_sync(self) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM bookings WHERE sync_state = 'pending_sync'"
            ).fetchone()
            return int(row["c"]) if row else 0

    def find_upcoming_confirmed_synced(self, now_utc: datetime) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM bookings
                WHERE status = 'CONFIRMED'
                  AND sync_state = 'synced'
                  AND calendar_event_id IS NOT NULL
                  AND end_ts > ?
                """,
                (fmt_utc(now_utc),),
            ).fetchall()
            return [self._hydrate_booking(conn, r) for r in rows]

    # ---- Sessions ----
    def create_session(
        self,
        room_id: str,
        now_utc: datetime,
        ttl_sec: int = 60,
        language: str = "hinglish",
    ) -> dict[str, Any]:
        session_id = str(uuid.uuid4())
        now_str = fmt_utc(now_utc)
        expires_str = fmt_utc(now_utc + timedelta(seconds=ttl_sec))
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (
                    id, room_id, state, context_json, language,
                    turn_count, expires_at, created_at, updated_at
                ) VALUES (?, ?, 'GREETING', '{}', ?, 0, ?, ?, ?)
                """,
                (session_id, room_id, language, expires_str, now_str, now_str),
            )
            row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return self._row_to_session(row)

    def get_session(self, session_id: str) -> Optional[dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return self._row_to_session(row) if row else None

    def update_session(
        self,
        session_id: str,
        *,
        state: str,
        context: dict[str, Any],
        language: str,
        turn_count: int,
        now_utc: datetime,
        ttl_sec: int = 60,
    ) -> dict[str, Any]:
        now_str = fmt_utc(now_utc)
        expires_str = fmt_utc(now_utc + timedelta(seconds=ttl_sec))
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE sessions
                SET state = ?, context_json = ?, language = ?,
                    turn_count = ?, expires_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (state, json.dumps(context), language, turn_count, expires_str, now_str, session_id),
            )
            row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return self._row_to_session(row)

    def expire_stale_sessions(self, now_utc: datetime) -> int:
        now_str = fmt_utc(now_utc)
        with self.connect() as conn:
            stale = conn.execute(
                """
                SELECT id, room_id FROM sessions
                WHERE state IN ('GREETING', 'COLLECTING', 'CONFIRMING')
                  AND expires_at < ?
                """,
                (now_str,),
            ).fetchall()
            if not stale:
                return 0
            conn.execute(
                """
                UPDATE sessions
                SET state = 'TIMEOUT', updated_at = ?
                WHERE state IN ('GREETING', 'COLLECTING', 'CONFIRMING')
                  AND expires_at < ?
                """,
                (now_str, now_str),
            )
            for s in stale:
                conn.execute(
                    """
                    INSERT INTO event_log (ts, session_id, booking_id, room_id, kind, payload_json)
                    VALUES (?, ?, NULL, ?, 'session_timeout', '{}')
                    """,
                    (now_str, s["id"], s["room_id"]),
                )
            return len(stale)

    @staticmethod
    def _row_to_session(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["context"] = json.loads(d.get("context_json") or "{}")
        return d

    # ---- Event Log & Retention ----
    def log_event(
        self,
        kind: str,
        *,
        session_id: Optional[str] = None,
        booking_id: Optional[str] = None,
        room_id: Optional[str] = None,
        payload: Optional[dict[str, Any]] = None,
        now_utc: Optional[datetime] = None,
    ) -> int:
        ts = fmt_utc(now_utc or utc_now())
        payload_json = json.dumps(payload or {}, ensure_ascii=False)
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO event_log (ts, session_id, booking_id, room_id, kind, payload_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (ts, session_id, booking_id, room_id, kind, payload_json),
            )
            return int(cur.lastrowid)

    def list_events(
        self,
        *,
        limit: int = 50,
        room_id: Optional[str] = None,
        kind: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if room_id:
            clauses.append("room_id = ?")
            params.append(room_id)
        if kind:
            clauses.append("kind = ?")
            params.append(kind)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(min(max(limit, 1), 200))
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM event_log {where} ORDER BY id DESC LIMIT ?",
                params,
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = json.loads(d.pop("payload_json") or "{}")
            out.append(d)
        return out

    def prune_old_logs(self, now_utc: datetime, retention_days: int = 7) -> None:
        cutoff = fmt_utc(now_utc - timedelta(days=retention_days))
        with self.connect() as conn:
            conn.execute("DELETE FROM event_log WHERE ts < ?", (cutoff,))
            conn.execute(
                "DELETE FROM sessions WHERE state IN ('DONE', 'TIMEOUT') AND updated_at < ?",
                (cutoff,),
            )
