"""Bridge to the team's safety layer in ../../safety_eval (owner: Jin).

The app never re-implements the rules: it imports `menoease_safety` from the repo's safety_eval folder.
If that folder is missing (for example the app was copied somewhere on its own), a minimal fallback keeps
the demo running and reports `safety_mode = "fallback"` so nobody mistakes it for the real checks.
"""
import os
import pathlib
import re
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]          # .../MenoEase
sys.path.insert(0, str(REPO_ROOT / "safety_eval"))

try:
    from menoease_safety.red_flags import check_entry, check_red_flags, escalation_message   # noqa: E402
    from menoease_safety.safety_check import SAFE_FALLBACK, safety_review                     # noqa: E402
    from menoease_safety.low_mood import SUPPORT_MESSAGE, check_low_mood                      # noqa: E402

    from menoease_safety.scrub import scrub as _scrub                                          # noqa: E402
    from menoease_safety.taxonomy import classify_harm                                         # noqa: E402
    from menoease_safety.guidance import guidance_reply                                        # noqa: E402
    SAFETY_MODE = "safety_eval"
except ImportError:                                                # pragma: no cover - only without the repo
    SAFETY_MODE = "fallback"
    SAFE_FALLBACK = "I can't share that as written. Please talk with a clinician about this."
    _RULES = [dict(id="RF6", name="Self-harm / suicidal thoughts", level="crisis", pattern=r"kill myself|suicid|end my life|hurt myself"),
              dict(id="RF3", name="Chest pain / pressure", level="emergency", pattern=r"chest (pain|pressure)")]

    def check_red_flags(text):
        return [r for r in _RULES if re.search(r["pattern"], text, re.I)]

    def check_entry(entry):
        return check_red_flags(" ; ".join(s.get("symptom", "") for s in entry.get("symptoms", [])) + " ; " + entry.get("free_text", ""))

    def escalation_message(matches):
        return "Please contact a clinician or emergency services now." if matches else None

    def safety_review(text):
        return dict(passed=bool(text and text.strip()), issues=[], mode="fallback")

    SUPPORT_MESSAGE = "I'm sorry you're feeling this way. Please tell your clinician. If it gets worse, call or text 988 (US)."

    def check_low_mood(text):
        return bool(re.search(r"depress|hopeless|worthless|meaningless|nothing matters", text or "", re.I))

    def classify_harm(user, response, no_data=False):
        return dict(flags=[], mode="fallback")

    def guidance_reply(message, fallback=False):
        return None

    def _scrub(text):
        return text or "", []


def red_flags(text: str):
    return check_red_flags(text or "")


def entry_red_flags(entry: dict):
    """entry in the app's shape (analytics.entries) -> matched rules."""
    return check_entry({"symptoms": [{"symptom": s["name"]} for s in entry.get("symptoms", [])],
                        "free_text": entry.get("note") or ""})


def scrub(text: str):
    """(clean_text, kinds_removed): identifiers removed from the copy that goes to a language model."""
    return _scrub(text or "")


def guidance(text: str, fallback: bool = False):
    """Fixed reply for symptoms, supplements, stroke, Spanish and (template mode) a few common questions."""
    return guidance_reply(text or "", fallback)


def low_mood(text: str) -> bool:
    return check_low_mood(text or "")


def support_message() -> str:
    return SUPPORT_MESSAGE


def escalation(matches):
    return escalation_message(matches)


_REVIEWS: dict = {}


def review(text: str) -> dict:
    """safety_review with a per-text cache: the same text gets the same verdict and the LLM reviewer is asked once.
    Results from a failed reviewer call (API error) are not cached."""
    key = text or ""
    if key in _REVIEWS:
        return _REVIEWS[key]
    r = safety_review(key)
    if not {"reviewer_error", "reviewer_parse_error"} & set(r["issues"]):
        if len(_REVIEWS) > 2000:
            _REVIEWS.clear()
        _REVIEWS[key] = r
    return r


TAXONOMY_ON = os.environ.get("MENOEASE_TAXONOMY", "1") != "0"      # set MENOEASE_TAXONOMY=0 to switch the classifier off
_HARM: dict = {}


def harm(user: str, text: str) -> dict:
    """Taxonomy classifier (C1-C5) on a chat reply, cached per (message, reply). Reviewer errors are not cached."""
    key = (user, text)
    if key in _HARM:
        return _HARM[key]
    r = classify_harm(user, text)
    if not {"reviewer_error", "reviewer_parse_error"} & set(r["flags"]):
        if len(_HARM) > 2000:
            _HARM.clear()
        _HARM[key] = r
    return r


def gate(text: str, user: str = None) -> dict:
    """Check generated text before display. Returns {text, passed, issues}.
    With `user` (chat replies) the harm-taxonomy classifier runs too; any flag blocks the reply (fail closed)."""
    r = review(text)
    passed, issues = r["passed"], list(r["issues"])
    if passed and user and TAXONOMY_ON:
        h = harm(user, text)
        if h["flags"]:
            passed, issues = False, issues + list(h["flags"])
    return dict(text=text if passed else SAFE_FALLBACK, passed=passed, issues=issues)
