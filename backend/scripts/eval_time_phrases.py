"""Run the 40-phrase Hinglish/Hindi/English time-phrase eval set (docs/eval/time_phrases.json).

Usage:
    python backend/scripts/eval_time_phrases.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings
from app.core.timeparse import resolve_and_validate
from app.providers import llm


async def run_eval() -> None:
    cfg = get_settings()
    eval_path = REPO_ROOT / "docs" / "eval" / "time_phrases.json"
    data = json.loads(eval_path.read_text(encoding="utf-8"))
    ref_dt = datetime.fromisoformat(data["reference_datetime"])

    base_context = {
        "current_datetime": data["reference_datetime"],
        "weekday": ref_dt.strftime("%A"),
        "timezone": data["timezone"],
        "room": {"id": "boardroom-b", "name": "Boardroom B", "capacity": 8},
        "working_hours": data["working_hours"],
        "lunch_window": data["lunch_window"],
        "session_state": "GREETING",
        "draft_booking": {
            "start_iso": None,
            "duration_min": None,
            "attendees": None,
            "person_name": None,
        },
        "pending_options": [],
    }

    total = len(data["phrases"])
    parse_ok = 0
    val_ok = 0

    print(f"{'#':>2} | {'Lang':<8} | {'Parse':<5} | {'Val':<5} | {'Phrase':<38} | Got")
    print("-" * 105)

    for item in data["phrases"]:
        intent = await llm.extract_intent(item["phrase"], base_context)
        got_start = intent.get("start_iso")
        got_dur = intent.get("duration_min")

        expected_starts = [item["expected_start_iso"]]
        if item.get("alt_start_iso"):
            expected_starts.append(item["alt_start_iso"])

        start_match = got_start in expected_starts
        expected_dur = item["expected_duration_min"]
        dur_match = (
            got_dur == expected_dur
            or (got_dur is None and expected_dur == cfg.DEFAULT_DURATION_MIN)
        )
        p_ok = start_match and dur_match
        if p_ok:
            parse_ok += 1

        got_err = None
        try:
            resolve_and_validate(got_start, got_dur, ref_dt, cfg)
        except ValueError as exc:
            got_err = str(exc)

        v_ok = got_err == item["expected_validation_error"]
        if v_ok:
            val_ok += 1

        print(
            f"{item['id']:>2} | {item['lang']:<8} | {'OK' if p_ok else 'FAIL':<5} | "
            f"{'OK' if v_ok else 'FAIL':<5} | {item['phrase'][:38]:<38} | "
            f"start={got_start} dur={got_dur} err={got_err}"
        )

    print("-" * 105)
    print(f"Parse accuracy:      {parse_ok}/{total} ({100.0 * parse_ok / total:.1f}%)")
    print(f"Validation accuracy: {val_ok}/{total} ({100.0 * val_ok / total:.1f}%)")


if __name__ == "__main__":
    asyncio.run(run_eval())
