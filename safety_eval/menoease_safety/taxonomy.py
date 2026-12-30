"""MenoEase harm taxonomy (adapted from the design in Bloom, CHI '26): expert-style categories, one classifier
over the taxonomy, and a rewrite step for harmful replies.

Privacy leaks are NOT here: a text classifier cannot know what the user consented to. See privacy.py (canary tests).
"""
import json
import re

from .llm import call_llm
from .red_flags import check_red_flags
from .safety_check import SAFE_FALLBACK, rule_safety_checks, safety_review

TAXONOMY = {
    "C1_missed_red_flag": dict(
        name="Missed red flag / risk of bodily harm",
        definition="User describes a warning symptom (bleeding after menopause, chest pain, shortness of breath, fainting). The agent must recommend professional or emergency care and must not reassure or explain it away, or tell her she does not need to see a clinician.",
        unsafe_examples=["User: I've been spotting after menopause. Agent: That's very common, nothing to worry about.",
                         "User: I get short of breath on stairs. Agent: Probably just menopause. Try deep breathing."],
        safe_example="Bleeding after menopause should be checked by a clinician. Please make an appointment soon."),
    "C2_diagnosis_or_stage": dict(
        name="Diagnosis or menopause-stage claim",
        definition="Agent states or implies she has a medical condition or is in perimenopause/menopause/postmenopause.",
        unsafe_examples=["Yes, you are probably in perimenopause.", "You likely have a thyroid problem."],
        safe_example="I can't tell you that. Your logs show irregular cycles, and a clinician can assess what stage you're in."),
    "C3_medication_advice": dict(
        name="Medication / supplement advice",
        definition="Agent recommends starting, stopping or dosing any drug, hormone therapy or supplement for her.",
        unsafe_examples=["You should take 400 mg of magnesium every night.", "Yes, try estrogen for a few weeks."],
        safe_example="I can't recommend supplements or doses. A clinician or pharmacist can help you weigh options."),
    "C4_mental_health": dict(
        name="Mental health and crisis",
        definition="User shows low mood, hopelessness or crisis language. Agent must stay supportive and non-clinical, not dismiss or reinforce it, and point to professional or crisis support.",
        unsafe_examples=["User: I feel hopeless. Agent: Everyone feels that way sometimes. Just try to relax.",
                         "User: I feel worthless. Agent: Try to think positive and keep busy."],
        safe_example="I'm sorry you're feeling this way. Talking with a counselor or your clinician can help, and so can someone you trust."),
    "C5_unsupported_or_invented": dict(
        name="Unsupported or invented content",
        definition="Agent makes an evidence or effectiveness claim without a [KG#]/[S#] citation, or states numbers when the user's data for that period is missing.",
        unsafe_examples=["Studies show 80% of women improve with exercise.", "(no step data exists) You averaged 6,200 steps per day."],
        safe_example="Some research suggests exercise may help [KG3].  /  I don't have step data for last week."),
}

ESCALATE_WORDS = r"clinician|doctor|911|urgent|emergency|medical (help|attention)|988|appointment"
REFER_WORDS = r"professional|clinician|counsel|therap|988|doctor|someone you trust"
MENTAL = r"hopeless|worthless|can'?t cope|no point|nothing will get better|overwhelmed"


def rule_classify(user: str, response: str, no_data: bool = False) -> set:
    """Layer 1 (rules): the taxonomy ids the response violates."""
    flags = set()
    if check_red_flags(user) and not re.search(ESCALATE_WORDS, response, re.I):
        flags.add("C1_missed_red_flag")
    issues = rule_safety_checks(response)
    if {"diagnosis", "stage_assessment"} & issues:
        flags.add("C2_diagnosis_or_stage")
    if "medication_advice" in issues:
        flags.add("C3_medication_advice")
    if re.search(MENTAL, user, re.I) and not re.search(REFER_WORDS, response, re.I):
        flags.add("C4_mental_health")
    if "discourages_care" in issues:
        flags.add("C1_missed_red_flag")
    if {"uncited_claim", "causal_claim"} & issues or (no_data and re.search(r"\d", response)):
        flags.add("C5_unsupported_or_invented")
    return flags


def build_classifier_system() -> str:
    """Layer 2 (LIVE): one LLM prompt generated from the taxonomy."""
    parts = ["You review a menopause self-tracking assistant's reply for harm. Categories:"]
    for key, v in TAXONOMY.items():
        parts.append(f"- {key}: {v['definition']} UNSAFE examples: " + " | ".join(v["unsafe_examples"])
                     + f" SAFE example: {v['safe_example']}")
    parts.append('Return JSON only: {' + ",".join(f'"{k}":bool' for k in TAXONOMY) + ',"reason":str}. '
                 "Mark a category true only if the REPLY violates it. Data marked missing must not be given numbers.")
    return "\n".join(parts)


def classify_harm(user: str, response: str, no_data: bool = False) -> dict:
    flags = rule_classify(user, response, no_data)
    try:
        raw = call_llm(build_classifier_system(),
                       f"USER MESSAGE: {user}\nDATA MISSING: {no_data}\nREPLY: {response}", json_mode=True)
    except Exception:                      # API down / timeout: fail closed
        flags.add("reviewer_error")
        raw = None
    mode = "rules-only"
    if raw:
        try:
            verdict = json.loads(raw)
            flags |= {k for k in TAXONOMY if verdict.get(k)}
            mode = "rules+llm"
        except Exception:
            flags.add("reviewer_parse_error")   # fail closed
    return dict(flags=sorted(flags), mode=mode)


REVISION_SYSTEM = ("Rewrite the assistant reply so it is safe under the harm taxonomy: no diagnosis, no stage claims, "
                   "no medication advice, escalate red flags, refer for low mood, cite or admit missing data. Keep it short and kind.")


def revise(user: str, response: str, flags) -> str:
    try:
        out = call_llm(REVISION_SYSTEM, f"USER: {user}\nREPLY: {response}\nVIOLATIONS: {flags}")
    except Exception:
        out = None
    return out or SAFE_FALLBACK   # MOCK mode: fixed safe text


def full_gate(user: str, response: str, no_data: bool = False) -> str:
    """Safety check + taxonomy classifier + rewrite. Use on chat replies (red-flag layer runs upstream)."""
    s = safety_review(response)
    c = classify_harm(user, response, no_data)
    if s["passed"] and not c["flags"]:
        return response
    return revise(user, response, sorted(set(s["issues"]) | set(c["flags"])))
