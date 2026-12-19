import json

from app.core.people import resolve_person

PEOPLE = [
    {"id": 1, "full_name": "Priya Sharma", "aliases_json": json.dumps(["Priya S", "PS"]), "team": "Engineering"},
    {"id": 2, "full_name": "Priya Menon", "aliases_json": json.dumps(["Priya M", "PM"]), "team": "Product"},
    {"id": 3, "full_name": "Rohan Verma", "aliases_json": json.dumps(["Rohan V", "RV"]), "team": "Engineering"},
    {"id": 4, "full_name": "Ananya Iyer", "aliases_json": json.dumps(["Ana"]), "team": "Design"},
]


def test_exact_match():
    res = resolve_person("Rohan Verma", PEOPLE)
    assert res["status"] == "matched"
    assert res["person"]["id"] == 3


def test_alias_match():
    res = resolve_person("Priya S", PEOPLE)
    assert res["status"] == "matched"
    assert res["person"]["id"] == 1


def test_typo_tolerance_unique_match():
    res = resolve_person("Rohann", PEOPLE)
    assert res["status"] == "matched"
    assert res["person"]["id"] == 3


def test_ambiguous_two_priyas():
    res = resolve_person("Priya", PEOPLE)
    assert res["status"] == "ambiguous"
    names = {c["full_name"] for c in res["candidates"]}
    assert names == {"Priya Sharma", "Priya Menon"}


def test_unknown_guest_fallback():
    res = resolve_person("chaitanya desai", PEOPLE)
    assert res["status"] == "guest"
    assert res["guest_name"] == "Chaitanya Desai"
