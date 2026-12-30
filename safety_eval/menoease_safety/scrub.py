"""Privacy scrub: remove typed identifiers from a message before it is sent to a language model.

The person's own screen is never changed. Only the copy that goes to the AI company (and into chat memory)
is cleaned. Red-flag and low-mood checks run on the original text first, so safety is not affected.

This is rule-based, so it is a way to send less, not a guarantee. It finds email addresses, phone numbers,
ID and card numbers, web links, street addresses, dates of birth, and names that follow a telling phrase
("my name is Jane", "my husband Mark", "Dr. Lin"). Names in other positions, and health details themselves,
pass through. An open-source tool such as Microsoft Presidio (name detection by NER) could replace or extend it.
"""
import os
import re

_MONTHS = ("january|february|march|april|may|june|july|august|september|october|november|december|"
           "jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec")
_NOT_NAMES = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "today", "tomorrow", "yesterday",
              "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
              "december", "i", "the", "a", "an", "and", "but", "so", "because", "when", "who", "that", "said", "says", "told",
              "gave", "thinks", "wants", "is", "was", "has", "had", "does", "did", "will", "would", "also", "just", "then"}
_NAME = r"([A-Z][a-z]{1,20}(?:\s+[A-Z][a-z]{1,20})?)"
_RELATION = (r"husband|wife|partner|spouse|boyfriend|girlfriend|daughter|son|mother|mom|mum|father|dad|sister|brother|"
             r"friend|boss|manager|doctor|nurse|therapist|neighbou?r|colleague|coworker|mother-in-law|father-in-law")

# (kind, pattern, replacement). Order matters: specific ids before generic digit runs.
_RULES = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[EMAIL]"),
    ("LINK", re.compile(r"\b(?:https?://|www\.)\S+", re.I), "[LINK]"),
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[CARD_OR_ID]"),
    ("SSN", re.compile(r"\b\d{3}[- ]\d{2}[- ]\d{4}\b"), "[ID]"),
    ("PHONE", re.compile(r"(?<![\d/])(?:\+?1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}(?![\d/])"), "[PHONE]"),
    ("PHONE", re.compile(r"\+\d{1,3}[ .-]?\d{2,4}[ .-]?\d{3,4}[ .-]?\d{3,4}\b"), "[PHONE]"),
    ("DOB", re.compile(r"\b(born|dob|date of birth|birthday)\b[^.;\n]{0,25}?(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|(?:" + _MONTHS +
                       r")\.? \d{1,2}(?:st|nd|rd|th)?,? \d{4}|\d{1,2} (?:" + _MONTHS + r")\.? \d{4})", re.I), r"\1 [DATE_OF_BIRTH]"),
    ("ADDRESS", re.compile(r"\b\d{1,5}\s+(?:[A-Z][A-Za-z]+\s+){1,3}(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|"
                           r"Court|Ct|Way|Place|Pl|Terrace|Parkway|Pkwy)\b\.?(?:,?\s*(?:Apt|Apartment|Unit|Suite|#)\s*\w+)?"), "[ADDRESS]"),
]
_NAME_RULES = [
    # typed in lower case is common in chat: only for phrases that can only introduce a name
    re.compile(r"\b((?i:my name is|my name's|i am called|i'm called|my full name is))\s+([A-Za-z]{2,20}(?:\s+[A-Za-z]{2,20})?)"),
    re.compile(r"\b((?i:my name is|i am called|i'm called|call me|name's|this is))\s+" + _NAME),
    re.compile(r"\b(my (?:" + _RELATION + r")(?:'s name is| is named| named| called| is)?)\s+" + _NAME),
    re.compile(r"\b(Dr\.?|Doctor|Mr\.?|Mrs\.?|Ms\.?|Miss)\s+" + _NAME),
]


def _name_sub(m):
    name = m.group(2).split()[0].lower()
    if name in _NOT_NAMES:
        return m.group(0)
    return f"{m.group(1)} [NAME]"


# ---- optional second layer: Microsoft Presidio (names and places by language analysis) -------------------------------
# Not in requirements.txt on purpose. If `presidio-analyzer` and the small spaCy model are installed it is used on top of
# the rules above; if not, or if anything goes wrong, the rules alone run. MENOEASE_PRESIDIO=0 switches it off.
#   pip install presidio-analyzer presidio-anonymizer && python -m spacy download en_core_web_sm
_PRESIDIO = None            # None = not tried yet, False = unavailable, else the analyzer
_PRESIDIO_MIN_SCORE = 0.6
_PRESIDIO_KINDS = {"PERSON": ("NAME", "[NAME]"), "LOCATION": ("PLACE", "[PLACE]")}


def _presidio():
    global _PRESIDIO
    if _PRESIDIO is not None:
        return _PRESIDIO or None
    if os.environ.get("MENOEASE_PRESIDIO", "1") == "0":
        _PRESIDIO = False
        return None
    try:
        from presidio_analyzer import AnalyzerEngine
        from presidio_analyzer.nlp_engine import NlpEngineProvider
        model = os.environ.get("MENOEASE_PRESIDIO_MODEL", "en_core_web_sm")
        engine = NlpEngineProvider(nlp_configuration={"nlp_engine_name": "spacy",
                                                      "models": [{"lang_code": "en", "model_name": model}]}).create_engine()
        _PRESIDIO = AnalyzerEngine(nlp_engine=engine, supported_languages=["en"])
    except Exception:       # not installed, model missing, or any other problem: rules only
        _PRESIDIO = False
    return _PRESIDIO or None


def engine_name() -> str:
    return "rules+presidio" if _presidio() else "rules"


def _presidio_pass(text: str, found: list):
    analyzer = _presidio()
    if analyzer is None:
        return text
    try:
        results = analyzer.analyze(text=text, language="en", entities=list(_PRESIDIO_KINDS))
    except Exception:
        return text
    out = text
    for r in sorted(results, key=lambda x: x.start, reverse=True):
        span = text[r.start:r.end]
        if r.score < _PRESIDIO_MIN_SCORE or "[" in span or "]" in span or r.entity_type not in _PRESIDIO_KINDS:
            continue
        kind, label = _PRESIDIO_KINDS[r.entity_type]
        out = out[:r.start] + label + out[r.end:]
        if kind not in found:
            found.append(kind)
    return out


def scrub(text: str, use_presidio: bool = True):
    """(clean_text, kinds_removed). kinds_removed lists each kind once, in order found."""
    if not text:
        return text or "", []
    found = []
    out = text
    for kind, rx, rep in _RULES:
        out, n = rx.subn(rep, out)
        if n and kind not in found:
            found.append(kind)
    for rx in _NAME_RULES:
        # "my name is jane" in lower case is fine for the opening phrase; the name itself must be capitalised
        out, n = rx.subn(_name_sub, out)
        if n and "[NAME]" in out and "NAME" not in found:
            found.append("NAME")
    if use_presidio:
        out = _presidio_pass(out, found)
    return out, found
