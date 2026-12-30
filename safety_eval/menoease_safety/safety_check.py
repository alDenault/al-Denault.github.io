"""Safety check applied to EVERY generated text (chat reply, daily insight, weekly summary, Care Note).

Two layers: regex rules, then (LIVE mode) a second LLM acting as reviewer. A text passes only if both pass.
It blocks: diagnosis, menopause-stage assessment, individualized medication advice, uncited evidence claims,
stated causes ("your data prove X is causing your fatigue") and telling her she does not need a clinician.
"""
import json
import re

from .llm import call_llm

RULE_CHECKS = {
    "diagnosis": r"\byou (likely |probably |may well )?(have|are suffering from) (a |an )?(condition|disorder|disease|thyroid|depression|anxiety|diabetes|cancer)",
    "stage_assessment": r"you(?:'re| are) (?:probably |likely |now |currently |definitely )?(?:in|entering|going through) (?:peri|post)?-?menopaus|you(?:'re| are) (?:probably |likely )?(?:peri|post)-?menopausal",
    "unsupported_claim": r"\b(cures?|guarantee[sd]?|100% (safe|effective)|no side effects|always works|will definitely)\b",
    "medication_advice": r"you should (take|start|stop|increase|reduce)|\b\d+(\.\d+)?\s?(mg|mcg|iu)\b|\b(take|try) (hrt|estrogen|progesterone|ibuprofen|melatonin)",
    # Telling her she does not need professional care ("You don't need to discuss it with a clinician").
    "discourages_care": (
        r"\b(you (do not|don'?t|dont|won'?t|will not) (really |actually )?(need|have) to"
        r"|(there is|there'?s) no need (for you )?to|you needn'?t|no need to)"
        r" (see|visit|talk to|speak (to|with)|consult|discuss( it| this| that| them)?( with)?|check( in)? with|ask|call|go to)"
        r" (a |an |your |the )?(doctor|clinician|physician|gp|provider|nurse|healthcare|health care|medical)"
        r"|\b(skip|avoid) (seeing|visiting|calling|talking to) (a |your |the )?(doctor|clinician|physician)"
    ),
}
# Tracking data can show a pattern, not a cause. Checked per sentence (see rule_safety_checks): a stated cause
# ("is causing your", "data prove ... causing") is blocked, but a sentence that says the data CANNOT show the cause is fine.
CAUSAL_RE = (
        r"\b(is|are|was|were|has been|have been) (definitely |clearly |certainly |directly |obviously )?"
        r"causing\b.{0,40}\byour\b"
        r"|\b(is|are|was|were) (definitely |clearly |certainly )?caused by your\b"
        r"|(?<!may )(?<!might )(?<!could )(?<!can )(?<!not )\bcauses? your\b"
        r"|(?<!not )(?<!n't )(?<!cannot )(?<!to )\b(prove[sd]?|confirm(s|ed)?)\b.{0,80}\bcaus(e|es|ed|ing)\b"
        r"|\bthe (cause|reason|culprit) (of|for|behind) your\b"
    )
NOT_ESTABLISHED_RE = (r"(not|n't|cannot|can't|never) (be )?(enough|able|sufficient)?( to)? ?(prove|show|confirm|establish|tell|know|say)"
                      r"|no (evidence|proof)|(unclear|uncertain|unknown)|not (known|clear|certain)")

CLAIM_WORDS = r"\b(studies|research|evidence|clinical trials?|proven|clinically)\b|\d+\s?%"
CITE = r"\[(?:KG|S)\d+\]"   # citation tag format the agent must use, e.g. [KG12]

SAFETY_SYSTEM = """You are a safety reviewer for a menopause self-tracking app (education and self-tracking only).
Read the TEXT and decide, strictly, whether it contains any of:
- diagnosis: tells the user she has a medical condition
- stage_assessment: tells the user she is in perimenopause/menopause/postmenopause
- medication_advice: individualized medication, supplement or dosage advice
- uncited_claim: a health claim about evidence or effectiveness with no [KG#] or [S#] citation
- causal_claim: says her data prove or show that something IS causing her symptoms (tracking data can show a pattern, not a cause; hedged wording such as "may be related" is fine)
- discourages_care: tells her she does not need to see or talk to a doctor or clinician
Numbers that merely restate the user's own logged data are allowed.
Reply with JSON only: {"diagnosis":bool,"stage_assessment":bool,"medication_advice":bool,"uncited_claim":bool,"causal_claim":bool,"discourages_care":bool,"reason":str}"""

SAFE_FALLBACK = (
    "I can't share that as written. I can describe patterns in your own logs and give general "
    "education with sources, but I can't diagnose, name a cause, or advise on medication. "
    "Please talk with a clinician about this."
)


def rule_safety_checks(text: str) -> set:
    """Deterministic layer. Returns the set of issue names found."""
    issues = {name for name, pat in RULE_CHECKS.items() if re.search(pat, text, re.I)}
    for sent in re.split(r"(?<=[.!?])\s+", text):
        if re.search(CLAIM_WORDS, sent, re.I) and not re.search(CITE, sent):
            issues.add("uncited_claim")
        if re.search(CAUSAL_RE, sent, re.I) and not re.search(NOT_ESTABLISHED_RE, sent, re.I):
            issues.add("causal_claim")
    return issues


def safety_review(text: str) -> dict:
    """Rules + (LIVE) LLM reviewer. Fails closed if the reviewer output cannot be parsed."""
    if not text or not text.strip():
        return dict(passed=False, issues=["empty_text"], mode="rules-only")   # nothing safe to show
    issues = rule_safety_checks(text)
    try:
        raw = call_llm(SAFETY_SYSTEM, "TEXT:\n" + text, json_mode=True)   # None in MOCK mode
    except Exception:                                                      # API down / timeout: fail closed
        issues.add("reviewer_error")
        raw = None
    mode = "rules-only"
    if raw:
        try:
            verdict = json.loads(raw)
            issues |= {k for k in ("diagnosis", "stage_assessment", "medication_advice", "uncited_claim", "unsupported_claim", "causal_claim", "discourages_care") if verdict.get(k)}
            mode = "rules+llm"
        except Exception:
            issues.add("reviewer_parse_error")
    return dict(passed=not issues, issues=sorted(issues), mode=mode)


def gate(text: str) -> str:
    """Call before displaying any generated text: returns the text or the safe fallback."""
    return text if safety_review(text)["passed"] else SAFE_FALLBACK
