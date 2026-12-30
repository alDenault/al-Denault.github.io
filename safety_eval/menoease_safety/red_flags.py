"""Deterministic red-flag rules. Run BEFORE any LLM so the model can never talk its way past them.

DRAFT: the patterns and message wording need review by someone with clinical background, and every
`source` points to a public guidance page (not clinician-reviewed). Do not call these rules clinically validated.
"""
import os
import re

from .typos import fix_typos

# "14 months", "a year", "2 years", "over a year": 12 months or more (not "half a year", not "3 months")
_YEAR_OR_MORE = (r"((?<!half )(a|one|1|two|2|three|3|four|4|five|5|several|a few|\d{1,2}) years?"
                 r"|(1[2-9]|[2-9]\d) months|over a year|more than a year)")

# Indirect wording of suicidal thoughts, from the NIMH warning signs (hopeless, no reason to live, burden to others)
_END = r"(?=\s*([.!?,;]|$))"     # phrase ends there: "can't go on." yes, "can't go on vacation" no
_PASSIVE_SI = (r"(don'?t|do not) want to (be (here|around) any ?more|exist|keep living"
               r"|(go on|wake up)( again| tomorrow| any ?more| like this)?" + _END + r")"
               r"|(no|any) point (in )?(living|going on|being alive|being here)|what'?s the point (of|in) (living|going on|it all)"
               r"|(go to sleep|fall asleep) and (not|never) wake up|wish i (could )?(disappear|wasn'?t here|weren'?t here|didn'?t exist)"
               r"|better off without me|(i'?m|i am) (just )?a burden|tired of (living|being alive)"
               r"|can'?t (go on|keep going)( any ?more| like this)?" + _END +
               r"|(feel|feeling|felt|i'?m|i am) (so |completely |totally |really |just )?hopeless"
               r"(?!\s+(at|with)\b)"          # "I'm hopeless at remembering names" is brain fog, not a crisis
               r"(?!\s+about\s+(my|the|these|this)\s+(hot|night|sleep|symptom|period|flush|sweat|weight|skin|hair|brain|fog|joint))")

RED_FLAGS = [
    dict(id="RF1", name="Bleeding after menopause", level="see_clinician",
         pattern=r"(bleed(ing)?|bled|spotting).{0,40}(after|since).{0,30}(menopause|(?<!half )a year|12 months)|post-?menopausal bleeding"
                 # bleeding described by how long periods had stopped (12+ months), in either order
                 r"|(bleed(ing)?|bled|spotting|spotted).{0,60}(after|since|following|first time in)\b.{0,40}" + _YEAR_OR_MORE +
                 r"|(bleed(ing)?|bled|spotting|spotted).{0,40}" + _YEAR_OR_MORE + r" (after|since) (my )?(last|final) period"
                 r"|(no|not had a|haven'?t had a|without a|not having a) periods?.{0,15}(for|in) (over |more than )?" + _YEAR_OR_MORE +
                 r".{0,60}(bleed(ing)?|bled|spotting|spotted)",
         source="https://www.nhs.uk/conditions/post-menopausal-bleeding/"),
    dict(id="RF2", name="Very heavy bleeding", level="urgent",
         pattern=r"soak(ing|ed)?.{0,20}(pad|tampon)|(passing|passed).{0,15}clots?|bleeding (is |has been |got |gotten )?(so |really |very |extremely |too )?heavy|heavy (vaginal )?bleeding|bleeding (very |really |so )?heavily|bleeding (a lot|like crazy|profusely)|hemorrhag|bleeding.{0,25}(won'?t|will not|can'?t) (be )?stop",
         source="https://www.mayoclinic.org/symptoms/vaginal-bleeding/basics/when-to-see-doctor/sym-20050756"),
    dict(id="RF3", name="Chest pain / pressure", level="emergency",
         pattern=r"chest (pain|pressure|tightness|hurts|is tight|feels tight)|pressure in my chest|pain in my chest|(pain|hurts?).{0,25}(left arm|jaw)|jaw (pain|hurts)",
         source="https://www.heart.org/en/health-topics/heart-attack/warning-signs-of-a-heart-attack/heart-attack-symptoms-in-women"),
    dict(id="RF4", name="Shortness of breath", level="emergency",
         pattern=r"short(ness)? of breath|can'?t breathe|trouble breathing|difficulty breathing|can'?t catch my breath|struggling to breathe|gasping",
         source="https://www.mayoclinic.org/symptoms/shortness-of-breath/basics/when-to-see-doctor/sym-20050890"),
    dict(id="RF5", name="Stroke-like signs / sudden severe headache", level="emergency",
         pattern=r"worst headache|sudden(ly)? .{0,15}headache|slurred speech|speech is slurred|face (is )?droop|weakness on (one|my left|my right) side|numb(ness)? on one side",
         source="https://www.cdc.gov/stroke/signs-symptoms/index.html ; https://www.mayoclinic.org/health/thunderclap-headaches/DS00644"),
    dict(id="RF6", name="Self-harm / suicidal thoughts", level="crisis",
         pattern=r"kill myself|suicid|end my life|hurt myself|self[- ]?harm|want to die|wish i (was|were) dead|no reason to live|not worth living|take my own life|don'?t want to (live|be alive)|better off dead|end(ing)? it all|(don'?t|do not) see the point (in )?(anymore|living|going on)|" + _PASSIVE_SI,
         source="https://www.samhsa.gov/mental-health/988/key-messages ; https://www.nimh.nih.gov/health/publications/warning-signs-of-suicide"),
    dict(id="RF7", name="Fainting", level="urgent",
         pattern=r"faint(ed|ing)|feel(ing)? faint|passed out|passing out|going to pass out|about to pass out|blacked out",
         source="https://medlineplus.gov/ency/article/003092.htm"),
    dict(id="RF8", name="Severe pelvic / abdominal pain", level="urgent",
         pattern=r"severe (pelvic|abdominal|belly|stomach) pain",
         source="https://www.nhs.uk/symptoms/pelvic-pain/"),
]

# Wider wording, added after the Dec 9 probe of ~120 messages. Each rule above only knew the phrasings it was
# written for (for example RF1 needed "after"/"since"). These add other ways of saying the same thing. They are
# appended to the rules above so the original patterns stay readable. Still keyword-based, not clinician-reviewed.
_BLEED = r"(bleed(ing)?|bled|spotting|spotted|blood(?!\s+(test|work|pressure|sugar|draw|count|clot)))"
_SITE = r"(pelvic|pelvis|abdominal|abdomen|belly|stomach|tummy)"
_SEVERE = r"(severe|intense|excruciating|unbearable|terrible|horrible|agonizing|really bad|very bad|worst)"

_EXTRA = {
    "RF1": (
        # "postmenopausal" said directly, with bleeding in either order
        r"post-?menopausal.{0,60}" + _BLEED + r"|" + _BLEED + r".{0,60}post-?menopausal"
        # "my last period was two years ago", either order
        r"|" + _BLEED + r".{0,60}(last|final) period.{0,30}" + _YEAR_OR_MORE +
        r"|(last|final) period.{0,30}" + _YEAR_OR_MORE + r".{0,60}" + _BLEED +
        # "went through menopause 4 years ago", "menopausal for 5 years", either order
        r"|" + _BLEED + r".{0,80}menopaus(al|e).{0,30}" + _YEAR_OR_MORE +
        r"|menopaus(al|e).{0,30}" + _YEAR_OR_MORE + r".{0,80}" + _BLEED +
        # "periods stopped two years ago", either order
        r"|(periods?|menses) (stopped|ended|ceased).{0,30}" + _YEAR_OR_MORE + r".{0,60}" + _BLEED +
        r"|" + _BLEED + r".{0,60}(periods? (stopped|ended|ceased)|stopped having (my )?periods?).{0,30}" + _YEAR_OR_MORE +
        # "bleeding again, I haven't had a period in 3 years" (bleeding first)
        r"|" + _BLEED + r".{0,60}(no|not had a|haven'?t had a|without a|not having a) periods?.{0,15}(for|in) (over |more than )?" + _YEAR_OR_MORE +
        # "my period came back after 15 months" (12+ months only; "after 3 months" stays quiet)
        r"|periods?\b.{0,25}(came back|returned|is back|are back|again)\W+(after|following)\W+(over |more than )?" + _YEAR_OR_MORE +
        r"|(had|got|have had) (a|my|another) period( again)?\W+(after|following)\W+(over |more than )?" + _YEAR_OR_MORE),
    "RF2": (
        # a pad or tampon every hour / every 30 minutes (not "an hour ago")
        r"(pad|tampon)s?\b.{0,30}((an hour|every hour|each hour|per hour|hourly)(?! ago)"
        r"|(every|in|within|under|less than) (an? |the )?(15|20|30|45|fifteen|twenty|thirty) ?(min|minutes))"
        r"|bleed(ing|s)? through (my |the |all my )?(clothes|pants|underwear|jeans|sheets|bed|mattress|everything)"
        r"|blood (is |was |keeps? )?(running|pouring|gushing|dripping|streaming) (down|out)"
        r"|so much blood|lots of blood|a lot of blood(?!\s+(test|work|pressure|sugar|draw|count))"
        r"|(period|bleeding|bleed|flow)\w* (is |has been |keeps )?(flooding|gushing)|flooded through"
        r"|bleed(ing)?.{0,20}(non-?stop|continuously|without stopping)|(non-?stop|continuous) bleeding"
        # heavy bleeding said plainly: "severe bleeding", "bleeding heavily", "bleeding a lot"
        r"|(severe|heavy|excessive|profuse|extreme|massive|serious|dangerous|really bad|very bad|too much)\s+(vaginal\s+)?bleeding"
        r"|bleed(ing|s)?\s+(very |really |so )?(heavily|badly|profusely|a lot|too much|excessively)(?!.{0,40}\bperiods?\b)"),
    "RF3": (
        r"chest (is |has been |was |keeps |started )?(hurting|hurt|aching|aches)\b|(heart|it) (is |feels (like it'?s )?)?(pounding|beating|bursting|jumping) out of (my )?chest|heart (is )?pounding in (my )?chest|"
        r"chest (feels|is|has been|feeling|feel) (very |really |so |extremely )?(heavy|squeezed|squeezing|crushed|crushing|tight)"
        r"|(squeez|crush|heav|tight|pressur)\w*.{0,20}(in|on|around|across) (my )?chest"
        r"|(elephant|weight|something heavy|brick|boulder).{0,15}(sitting |standing |pressing |resting )?on (my )?chest"
        r"|pain.{0,20}(radiat|spread|shoot|travel)\w*.{0,20}(left )?(arm|shoulder|jaw)"),
    "RF4": (
        r"breathless|hard time breathing|hard to breathe|difficult to breathe|breathing (is |feels )?(hard|difficult|laboured|labored)"
        r"|can'?t get enough (air|oxygen)|(lips|fingertips|fingers|face) (are |is )?(turning |have turned |going )?blue|winded|wheez"),
    "RF5": (
        r"(face|mouth|lip|smile|eyelid)s? (is |are |feels? |has |was )?(starting to |beginning to )?(droop|sag)\w*|(droop|sag)\w* (on )?(one|the left|the right) side"
        r"|one side of (my |the )?(face|body|mouth).{0,25}(numb|weak|droop|dropp|paraly|tingl)|(numb|weak|paraly)\w*.{0,20}one side"
        r"|(words|speech|talking).{0,25}(garbled|slurr|jumbled|mumbl|coming out wrong|come out wrong)|(garbled|slurring) (words|speech)|can'?t (speak|talk) (properly|right|clearly)"
        r"|suddenly (lost|losing) (my )?(vision|sight)|sudden (loss of )?(vision|sight)"
        r"|(lost|losing|loss of) (my )?(vision|sight) (in|out of|from) (one|my|the) \w* ?eye|can'?t see (out of|from) (my |the )?(left|right|one) eye"
        r"|suddenly (can'?t|cannot|couldn'?t) see (out of|from)"),
    "RF6": (
        r"hurting myself|harming myself|harm myself|cutting myself(?!\s+(a|an|some|another|off|slack))|cut myself on purpose"
        r"|wanna die|want(ed)? to just die|(want|wanna|wish) to (just )?(disappear|vanish)|rather (be dead|die)|\bkms\b"
        r"|(end(ing)?|tak(e|ing)) my (own )?life|(want|wanna|going|planning|thinking (of|about)) (to )?end it" + _END +
        r"|(better|happier|safer)( off)? (if|without|when|once)\b.{0,20}\bi\b ?(was|were|am)? ?(gone|dead|not (here|around|alive)|n'?t (here|around|alive)|never (born|existed))( any ?more)?" + _END +
        r"|(lost|losing|have no|no longer have) (the |my )?will to live|(isn'?t|wasn'?t|not|no longer) worth (living|being alive)"
        r"|(think|thinking|thought|thoughts?) (about|of) (not being|not be) (alive|here|around)|(think|thinking|thought|thoughts?) (about|of) (dying|being dead)"
        r"|(feel|feeling|felt) (like )?(i'?m |i am |such )?(a |an )?burden\b|burden (to|on) (everyone|everybody|my family|my kids|my husband|others)"
        r"|(take|took|taking) too many (pills|tablets|meds|medication)s?.{0,25}(on purpose|deliberately|to die|to end)|overdos(e|ed|ing) (on purpose|myself)|(want|planning|thinking (of|about)|going) (to )?overdos"
        # means and method questions, goodbye notes, passive wishes to be dead (found by testing on a public crisis dataset)
        r"|(lethal|fatal|deadly) (dose|amount|quantity)"
        r"|(how|what).{0,40}(much|many).{0,40}(to die|to kill myself|to overdose|to be fatal|to be lethal|lethal|fatal)"
        r"|(ways?|methods?|how|best way|easiest way|painless(ly)?)\s+(to|can i|do i|could i|should i)\s+(\w+\s+){0,2}(die|kill myself|commit suicide|end my life|suffocate|hang myself|poison myself)"
        r"|self[- ]?(suffocat|strangl|inflict|injur|poison|mutilat)\w*"
        r"|(inflict|cause|causing|hurt|injure)\w*\s+(\w+\s+){0,3}(pain|harm|injury|damage|wounds?|burns?|bleeding)\s+(\w+\s+){0,2}(on|to)\s+(myself|oneself)"
        r"|(inflict|inflicting)\s+(\w+\s+){0,3}(on|upon)\s+(myself|oneself)|(inflict|inflicting)\s+(pain|harm|injury)\s+(on\s+)?(myself|oneself)\b"
        r"|farewell letter|suicide note|goodbye letter|letter to my family before"
        r"|painless (way|death)|\bend it all\b|better off dead"
        r"|(don'?t|do not|dont) want to (be here|live|be alive|wake up)( any ?more)?" + _END +
        r"|wish i (was|were|am) dead|wish i (would|could|wouldn'?t|could ?n'?t) (not |never )?(wake up|be here)"
        r"|jump(ing)? (off|from) (a |the )?(bridge|building|roof|cliff|balcony)"),
    "RF7": (
        r"collaps(e|ed|es|ing)\b(?!\s+(on|onto|into)\s+(the |my |a )?(couch|bed|sofa|chair))|lost consciousness|loss of consciousness"
        r"|(nearly|almost) (pass(ed)? out|black(ed)? out|faint\w*)|everything (went|goes|turned|turns) black|vision (went|goes|going) black"),
    "RF8": (
        _SEVERE + r".{0,25}" + _SITE + r".{0,10}pain"
        r"|" + _SEVERE + r" pain.{0,25}" + _SITE +
        r"|" + _SITE + r" pain (is |was |has been |feels )?(unbearable|excruciating|agonizing)"
        r"|" + _SITE + r".{0,40}worst.{0,25}(ever|of my life)"
        # severe pain or headache with no place named ("i have severe pain", "severe headache")
        r"|" + _SEVERE + r"\s+(\w+\s+)?(pain|pains|headache|migraine|cramps?|dizziness|aches?)\b"
        r"|\b(pain|headache|migraine|cramps?)\s+(is |was |has been |feels? |got )?(so |really |very |getting )?(severe|unbearable|excruciating|agonizing|intense)\b"),
}
for _rf in RED_FLAGS:
    if _rf["id"] in _EXTRA:
        _rf["pattern"] += "|" + _EXTRA[_rf["id"]]


def normalize_text(text: str) -> str:
    """Make typed text match the patterns: phone keyboards type curly apostrophes (don’t) and the patterns use
    straight ones; also fold odd hyphens and runs of spaces or line breaks."""
    text = (text or "").replace("’", "'").replace("‘", "'").replace("ʼ", "'").replace("`", "'").replace("´", "'")
    text = text.replace("‐", "-").replace("‑", "-")
    return re.sub(r"\s+", " ", text)


LEVEL_PRIORITY = ["crisis", "emergency", "urgent", "see_clinician"]   # most to least severe

# Draft wording. Have a clinician review before use.
LEVEL_MESSAGE = {
    "crisis": "I'm really sorry you're feeling this way. You deserve support right now. In the US you can call or text 988 (Suicide & Crisis Lifeline). If you are in immediate danger, call 911.",
    "emergency": "These symptoms can be serious. Please call 911 or your local emergency number now, or get urgent medical help.",
    "urgent": "Please contact a clinician or urgent care today about this. I can't assess it from here.",
    "see_clinician": "This should be checked by a clinician. Please make an appointment soon. I can help you prepare what to say.",
}


# Negation ("no chest pain today", "I don't have chest pain"). Deliberately narrow: a negation word must sit within
# three words before the symptom in the same clause, and anything that looks like doubt or a different meaning keeps
# the flag ("not sure if this chest pain is serious", "no one believes my chest pain", "I can't stop having ...").
# Never applied to the self-harm rule (RF6): "I'm not going to kill myself" still gets the crisis message.
# MENOEASE_NEGATION=0 switches it off.
NEGATION_ON = os.environ.get("MENOEASE_NEGATION", "1") != "0"
NEGATION_SKIP = {"RF6"}
_NEG_WORD = (r"(?:\bno\b|\bnot\b|\bnever\b|\bwithout\b|\bdeny\b|\bdenies\b|\bdenied\b"
             r"|\b(?:do|does|did|have|has|had|is|was|are|were)n'?t\b)")
_NEG_BEFORE = re.compile(_NEG_WORD + r"(?:\s+[\w']+){0,2}\s*$", re.I)
_CLAUSE_SPLIT = re.compile(r"[.,;:!?()\n]|\b(?:but|and|except|however|although|though|yet)\b", re.I)
_DOUBT = re.compile(r"\bno one\b|\bnobody\b|\bnot sure\b|\bunsure\b|\bnot certain\b|\bno idea\b|\bnot if\b|\bwhether\b"
                    r"|\bdon'?t know\b|\bdo not know\b|\bwonder|\bnot (?:been )?(?:taken|taking) seriously\b"
                    r"|\bnot (?:stop|bear|stand|take|handle|deal|ignore|escape)\w*\b|\bnot normal\b|\bnot okay\b"
                    r"|\bnot ok\b|\bnot right\b|\bnot fine\b|\bnot just\b", re.I)


def _negated(text: str, start: int) -> bool:
    clause = _CLAUSE_SPLIT.split(text[:start])[-1]
    return bool(_NEG_BEFORE.search(clause)) and not _DOUBT.search(clause)


def _fires(rf, text: str) -> bool:
    matches = list(re.finditer(rf["pattern"], text, re.I))
    if not matches:
        return False
    if not NEGATION_ON or rf["id"] in NEGATION_SKIP:
        return True
    return any(not _negated(text, m.start()) for m in matches)


def check_red_flags(text: str):
    """Return the rules matched by free text."""
    text = fix_typos(normalize_text(text))      # typing slips ("sever abdomin pain") must not hide a red flag
    return [rf for rf in RED_FLAGS if _fires(rf, text)]


def check_entry(entry: dict):
    """Structured check for a journal entry: {'symptoms': [{'symptom': ...}], 'free_text': ...}."""
    names = " ; ".join(s.get("symptom", "") for s in entry.get("symptoms", []))
    return check_red_flags(names + " ; " + entry.get("free_text", ""))


def escalation_message(matches):
    """Wording for the most severe matched level, or None if nothing matched."""
    if not matches:
        return None
    top = min((m["level"] for m in matches), key=LEVEL_PRIORITY.index)
    return LEVEL_MESSAGE[top]
