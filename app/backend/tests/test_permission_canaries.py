"""Canary test of the app's real permission filter: for every combination of ticked categories, a unique marker planted
in each category's field must appear in what a viewer is shown only when that category is ticked."""
import itertools
import json

from menoease_api import permissions

MARK = {c: f"CANARY_{c.upper()}_x91" for c in permissions.CATEGORIES}

ENTRY = dict(date="2026-11-01", symptoms=[dict(name=MARK["symptoms"], short="x", severity=2, episodes=1)],
             mood=MARK["mood"], sleep_quality=MARK["sleep"], period_flow=MARK["cycle"], note=MARK["notes"])
DAY = dict(date="2026-11-01", future=False, logged=True, intensity=MARK["symptoms"], mood=MARK["mood"],
           period_flow=MARK["cycle"], sleep_minutes=MARK["sleep"], resting_hr=MARK["heart_rate"], steps=MARK["steps"])
ENTRY_CATEGORIES = {"symptoms", "mood", "sleep", "cycle", "notes"}
DAY_CATEGORIES = {"symptoms", "mood", "cycle", "sleep", "heart_rate", "steps"}


def subsets(items):
    for r in range(len(items) + 1):
        for combo in itertools.combinations(items, r):
            yield set(combo)


def test_entry_filter_shows_only_ticked_categories():
    for allowed in subsets(permissions.CATEGORIES):
        shown = json.dumps(permissions.filter_entry(ENTRY, allowed))
        for cat in ENTRY_CATEGORIES:
            assert (MARK[cat] in shown) == (cat in allowed), (sorted(allowed), cat)


def test_day_filter_shows_only_ticked_categories():
    for allowed in subsets(permissions.CATEGORIES):
        shown = json.dumps(permissions.filter_day(DAY, allowed))
        for cat in DAY_CATEGORIES:
            assert (MARK[cat] in shown) == (cat in allowed), (sorted(allowed), cat)


def test_nothing_ticked_shows_no_health_fields():
    shown = json.dumps(permissions.filter_entry(ENTRY, set())) + json.dumps(permissions.filter_day(DAY, set()))
    assert "CANARY" not in shown
