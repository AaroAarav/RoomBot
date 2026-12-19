"""Seed 3 meeting rooms and 10 sample people (including two Priyas) into SQLite."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings
from app.db import Database


SEED_ROOMS = [
    {
        "id": "huddle-a",
        "name": "Huddle A",
        "capacity": 4,
        "calendar_id": "local:huddle-a",
        "features": ["tv", "whiteboard"],
    },
    {
        "id": "boardroom-b",
        "name": "Boardroom B",
        "capacity": 8,
        "calendar_id": "local:boardroom-b",
        "features": ["tv", "video_bar", "whiteboard"],
    },
    {
        "id": "studio-c",
        "name": "Studio C",
        "capacity": 12,
        "calendar_id": "local:studio-c",
        "features": ["projector", "video_bar", "whiteboard"],
    },
]

SEED_PEOPLE = [
    {"full_name": "Priya Sharma", "aliases": ["Priya S", "PS"], "email": "priya.sharma@roombot.local", "telegram_chat_id": None, "team": "Engineering"},
    {"full_name": "Priya Menon", "aliases": ["Priya M", "PM"], "email": "priya.menon@roombot.local", "telegram_chat_id": None, "team": "Product"},
    {"full_name": "Rohan Verma", "aliases": ["Rohan V", "RV"], "email": "rohan.verma@roombot.local", "telegram_chat_id": None, "team": "Engineering"},
    {"full_name": "Ananya Iyer", "aliases": ["Ananya I", "Ana"], "email": "ananya.iyer@roombot.local", "telegram_chat_id": None, "team": "Design"},
    {"full_name": "Vikram Rao", "aliases": ["Vikram R", "Vik"], "email": "vikram.rao@roombot.local", "telegram_chat_id": None, "team": "Operations"},
    {"full_name": "Neha Gupta", "aliases": ["Neha G"], "email": "neha.gupta@roombot.local", "telegram_chat_id": None, "team": "Marketing"},
    {"full_name": "Arjun Nair", "aliases": ["Arjun N"], "email": "arjun.nair@roombot.local", "telegram_chat_id": None, "team": "Engineering"},
    {"full_name": "Kavya Joshi", "aliases": ["Kavya J"], "email": "kavya.joshi@roombot.local", "telegram_chat_id": None, "team": "Product"},
    {"full_name": "Siddharth Patel", "aliases": ["Sid", "Siddharth P"], "email": "sid.patel@roombot.local", "telegram_chat_id": None, "team": "Sales"},
    {"full_name": "Meera Kulkarni", "aliases": ["Meera K"], "email": "meera.kulkarni@roombot.local", "telegram_chat_id": None, "team": "People"},
]


def seed_database(db: Database) -> None:
    with db.connect() as conn:
        for r in SEED_ROOMS:
            conn.execute(
                """
                INSERT INTO rooms (id, name, capacity, calendar_id, features_json, active)
                VALUES (?, ?, ?, ?, ?, 1)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    capacity = excluded.capacity,
                    features_json = excluded.features_json,
                    active = 1
                """,
                (r["id"], r["name"], r["capacity"], r["calendar_id"], json.dumps(r["features"])),
            )

        for p in SEED_PEOPLE:
            conn.execute(
                """
                INSERT INTO people (full_name, aliases_json, email, telegram_chat_id, team)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(email) DO UPDATE SET
                    full_name = excluded.full_name,
                    aliases_json = excluded.aliases_json,
                    team = excluded.team
                """,
                (
                    p["full_name"],
                    json.dumps(p["aliases"]),
                    p["email"],
                    p["telegram_chat_id"],
                    p["team"],
                ),
            )


def main() -> None:
    cfg = get_settings()
    db_path = Path(cfg.DATABASE_PATH)
    if not db_path.is_absolute():
        db_path = (BACKEND_DIR / db_path).resolve()
    db = Database(db_path)
    seed_database(db)
    rooms = db.list_rooms()
    people = db.list_people()
    print(f"Seeded {len(rooms)} rooms and {len(people)} people into {db_path}")
    for r in rooms:
        print(f"  - {r['id']} ({r['name']}, cap {r['capacity']}, cal={r['calendar_id']})")


if __name__ == "__main__":
    main()
