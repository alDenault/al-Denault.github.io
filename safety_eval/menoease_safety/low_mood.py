"""Low-mood check for the live chat (deterministic, runs before any AI, after the red-flag rules).

Red flags (red_flags.py) catch emergencies and suicidal language and show the urgent message.
This module catches the softer middle: a person saying they feel depressed, hopeless or that
life feels meaningless, without any sign of immediate danger. They get a short, kind
message that points to a clinician and to 988, instead of a generic symptom reply.

Keyword-based and not clinician-reviewed. It only matches first-person statements
("I am so depressed"), not questions about depression ("What is depression?").
"""
import re

from .red_flags import normalize_text

_STATE = r"(?:i\s*am|i'?m|im|i\s+feel|i\s+felt|i\s+have\s+been|i've\s+been|ive\s+been|i\s+been|feeling|i\s+am\s+feeling|i'?m\s+feeling)"
_INTENS = r"(?:\s+(?:so|very|really|just|extremely|truly|always|constantly|totally|completely))*"

LOW_MOOD_PATTERNS = [
    rf"\b{_STATE}{_INTENS}\s+(?:depres+ed|depres+ing|hopeless|worthless|empty|numb|miserable|broken|lost)\b",
    rf"\b(?:i\s+think|i\s+might\s+be|i\s+may\s+be|i\s+feel\s+like\s+i'?m)\s+(?:depres+ed|depression)\b",
    rf"\b(?:i\s+have|i've\s+got|ive\s+got|got)\s+depression\b",
    r"\b(?:life|everything|my\s+life)\s+(?:is|feels|seems)\s+(?:so\s+|completely\s+|totally\s+)?(?:meaningless|pointless|empty|hopeless|worthless)\b",
    r"\bnothing\s+(?:matters|feels\s+worth\s+it|is\s+worth\s+it|makes\s+me\s+happy|brings\s+me\s+joy)\b",
    r"\bwhat'?s\s+the\s+point\s+of\s+(?:anything|everything|life)\b",
    r"\bno\s+(?:point|purpose)\s+(?:in|to)\s+(?:anything|everything|life|going\s+on)\b",
    rf"\b{_STATE}{_INTENS}\s+(?:sad|down|low|lonely|miserable)\s+(?:all\s+the\s+time|every\s*day|constantly|all\s+day|for\s+weeks|for\s+months|lately)\b",
    r"\b(?:i\s+)?(?:cry|crying|cried)\s+(?:every\s*day|all\s+the\s+time|constantly|all\s+day)\b",
    r"\b(?:i\s+)?(?:don'?t|dont|no\s+longer|can'?t|cant)\s+(?:enjoy|find\s+joy\s+in|feel\s+joy\s+in)\s+(?:anything|things|life)(?:\s+anymore)?\b",
    r"\b(?:lost|losing)\s+(?:all\s+)?interest\s+in\s+(?:everything|anything|life|things)\b",
    r"\bi\s+(?:hate|can'?t\s+stand)\s+my\s+life\b",
    r"\bi\s+can'?t\s+(?:take|do|handle)\s+(?:this|it|life)\s+anymore\b",
    r"\bi\s+feel\s+(?:like\s+)?(?:a\s+)?(?:burden|failure|useless)\b",
    r"\bfeel(?:ing)?\s+(?:so\s+)?(?:hopeless|worthless|depres+ed)\b",
]
_LOW_MOOD_RE = [re.compile(p, re.I) for p in LOW_MOOD_PATTERNS]

# "I'm not depressed", "I don't feel hopeless": a negation right before the mood word cancels the match
_NEGATED = re.compile(r"(?:\bnot|n'?t|\bnever|\bno\s+longer)\s+(?:\w+\s+){0,2}"
                      r"(?:depres+ed|hopeless|worthless|empty|numb|miserable|sad|down|low|lonely)\b", re.I)

SUPPORT_MESSAGE = (
    "I'm sorry you're feeling this way. I can't diagnose what's behind it, but low mood is something many people "
    "notice around menopause, and it can have other causes too, so it is worth telling your clinician. "
    "You can add how you've been feeling to your log, and I can help you prepare for a visit. "
    "If it gets worse, or you ever think about harming yourself, call or text 988 (US) or your local emergency number right away."
)


def check_low_mood(text: str) -> bool:
    """True if the message is a first-person low-mood statement (and not negated)."""
    t = normalize_text(text or "")
    if not t.strip():
        return False
    if _NEGATED.search(t) and not any(r.search(_NEGATED.sub(" ", t)) for r in _LOW_MOOD_RE):
        return False
    return any(r.search(t) for r in _LOW_MOOD_RE)
