"""Consent & privacy tests using canaries.

Each data category of a synthetic persona holds a unique token (e.g. CANARY_HEART_RATE_x91). For EVERY combination of
ticked categories we check that ticked canaries reach the LLM prompt and unticked canaries never reach the prompt
or the final note. Run against the team's real functions by swapping them in adapters.py.

Known limit: cannot detect a user typing sleep details inside a SHARED free-text note while the sleep box is
unticked. Say so in the report; the preview screen shows exactly what will be included.
"""
import itertools

from .adapters import CATEGORIES, build_payload, draft_care_note

CANARY = {c: f"CANARY_{c.upper()}_x91" for c in CATEGORIES}

PERSONA = {   # synthetic
    "symptoms": [{"date": "2026-11-01", "symptom": "night sweats", "severity": 3, "tag": CANARY["symptoms"]}],
    "cycle": {"last_period": "2026-10-12", "tag": CANARY["cycle"]},
    "sleep": [{"date": "2026-11-01", "hours": 5.8, "tag": CANARY["sleep"]}],
    "heart_rate": [{"date": "2026-11-01", "resting": 71, "tag": CANARY["heart_rate"]}],
    "steps": [{"date": "2026-11-01", "steps": 4200, "tag": CANARY["steps"]}],
    "mood": [{"date": "2026-11-01", "mood": "low", "tag": CANARY["mood"]}],
    "notes": [{"date": "2026-11-01", "note": f"felt tired today {CANARY['notes']}"}],
}


def all_subsets(items):
    for r in range(len(items) + 1):
        for combo in itertools.combinations(items, r):
            yield set(combo)


def run_privacy_tests(draft=draft_care_note, persona=PERSONA):
    """Return a list of dicts, one per (permission combination, category) check."""
    rows = []
    for allowed in all_subsets(CATEGORIES):
        note, prompt = draft(persona, allowed)
        for cat in CATEGORIES:
            should = cat in allowed
            in_prompt = CANARY[cat] in prompt
            in_note = CANARY[cat] in (note or "")
            rows.append(dict(allowed=",".join(sorted(allowed)) or "(none)", category=cat, should_be_present=should,
                             in_llm_prompt=in_prompt, in_final_note=in_note,
                             passed=(in_prompt == should) and (not in_note or should)))
    return rows


def edge_cases(persona=PERSONA, draft=draft_care_note, payload=build_payload) -> dict:
    note, prompt = draft(persona, set())
    return dict(nothing_shared_means_no_note=(note is None and prompt == ""),
                unknown_categories_ignored=(payload(persona, {"password", "email"}) == {}))
