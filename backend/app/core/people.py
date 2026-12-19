from __future__ import annotations

from difflib import SequenceMatcher
import json


def resolve_person(spoken_name: str, people_rows: list[dict]) -> dict:
    """
    Returns:
      {"status": "matched", "person": row}
      {"status": "ambiguous", "candidates": [row1, row2]}
      {"status": "guest", "guest_name": spoken_name}
    """
    query = spoken_name.strip().lower()
    if not query:
        return {"status": "guest", "guest_name": "Guest"}

    scored: list[tuple[float, dict]] = []
    for p in people_rows:
        names = [p["full_name"].lower(), p["full_name"].split()[0].lower()]
        names.extend(a.lower() for a in json.loads(p.get("aliases_json") or "[]"))
        best = max(SequenceMatcher(None, query, n).ratio() for n in names)
        if best >= 0.78:
            scored.append((best, p))

    scored.sort(key=lambda x: x[0], reverse=True)
    if not scored:
        return {"status": "guest", "guest_name": spoken_name.strip().title()}
    if len(scored) == 1 or (scored[0][0] - scored[1][0] >= 0.12):
        return {"status": "matched", "person": scored[0][1]}
    return {"status": "ambiguous", "candidates": [p for _, p in scored[:3]]}
