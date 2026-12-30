"""Typo tolerance for the red-flag rules. Used only for matching: the user's text is never changed on screen.

Someone in pain types "sever abdomin pain", not the textbook words, and an exact-spelling rule misses it.
Each word in a message that is not a known word and sits one small typing slip away (two for long words) from a
word the rules use is read as that word. Real English words are never changed: the list below holds the real
words that sit that close to a rule word (for example "shaking" is near "soaking", "breeding" near "bleeding"),
built once from an English word list. Keyword matching with this helper is still not spell-checking: it covers
common slips, not every misspelling.
"""
import re

# Words the rules use, where a slip is most likely to hide a red flag.
VOCAB = frozenset("""
    abdomen abdominal bleeding breathe breathing breathless burden chest clots collapsed consciousness drooping
    excruciating faint fainted fainting harming headache heavy hopeless hurting menopause myself numbness
    overdose pelvic period periods postmenopausal pressure severe shortness slurred soaking spotting stomach
    suicidal suicide tampon terrible unbearable unconscious vision
""".split())

# Real words close to a VOCAB word. These are left alone.
REAL_WORDS_NEAR_VOCAB = frozenset("""
    abdomens abdominally bathing beaching beating berating berthing bleaching bleating bleeping blending borden
    breaching breading breaking breasting breath breathed breather breathers breathes breathier breathiest
    breathings breathlessly breaths breathy breeching breeding broaching burdens cheat chert chess chests chesty
    clods clogs clops cloth cloths clouts cloys collapse collapses collared collated colts consciousnesses coots
    crest drooling dropping excruciatingly excruciation excruciations fainter faints feint feinted feinting
    flint hamming harding haring harking harping headaches headachy heady heave homeless hunting hurling
    hurtling menopausal mesopause overdoes overdone overdosed overdoses pelvis pernod pernods pressured
    pressures sever severed severer severn severs shaking sharpness shirtless shoreless shortens shortest
    shorties showiness slaking slotting slurped smartness snaking soakings soaping soaring socking softness
    soreness spatting spitting sportiness sporting spouting spurred staking stomachs stoutness suicides swotting
    tampan tampons tarpon terribly unbearably unbeatable unbreakable unconsciously uneatable unreadable
    unsealable unwearable virion visions
""".split())

# Slips that edit distance cannot catch (very short words, a missing space, a real word used for another).
ALIASES = {"paen": "pain", "pian": "pain", "chestpain": "chest pain", "abdomin": "abdominal", "paiin": "pain", "painn": "pain"}
_SEVER = re.compile(r"\b(?:sever|seve|sevre)(?=\s+(?:\w+\s+)?(?:pain|headache|bleeding|cramps?|abdominal|abdomin\w*|pelvic|stomach|belly))", re.I)
_CANT_BREATH = re.compile(r"\b(can'?t|cannot|unable to|trouble|hard to|difficult to) breath\b", re.I)


def _distance(a: str, b: str, limit: int) -> int:
    """Edit distance with swaps of neighbouring letters counted as one slip (stops early past `limit`)."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[-1]


_PAIN_NEXT = re.compile(r"\b([^\W\d_]{3,6})(?=\s+(?:pains?|pressure|tightness|tight)\b)", re.I)


def _chest_before_pain(match):
    """"ches pain", "chet pain": a short word right before "pain" that is one slip from "chest"."""
    w = match.group(1).lower()
    return "chest" if w != "chest" and w[0] == "c" and _distance(w, "chest", 1) <= 1 else match.group(1)


def _fix_word(match):
    word = match.group(0)
    low = word.lower()
    doubled = re.sub(r"(.)\1{2,}", r"\1\1", low)       # "bleeeding" -> "bleeding"
    single = re.sub(r"(.)\1{2,}", r"\1", low)          # "chesttt" -> "chest"
    for cand in (doubled, single):
        if cand != low and cand in VOCAB:
            return cand
    low = doubled
    if low in ALIASES:
        return ALIASES[low]
    if len(low) < 5 or low in VOCAB or low in REAL_WORDS_NEAR_VOCAB:
        return word
    for v in VOCAB:
        limit = 2 if len(v) >= 9 else 1
        if low[0] == v[0] and _distance(low, v, limit) <= limit:
            return v
    return word


# Short and common words the rules use. A dictionary spell-checker (pyspellchecker) fixes unknown words
# that are one or two slips from one of these or from VOCAB. Real dictionary words are never touched.
SPELL_TARGETS = VOCAB | frozenset("""
    pain pains chest blood bleed bled faint dizzy heart dead die dying kill hurt harm cutting overdose
    suicide lethal breath life lost passed consciousness
""".split())

try:                                                              # optional: without it only the built-in corrector runs
    from spellchecker import SpellChecker
    _SPELL = SpellChecker()
except Exception:                                                 # pragma: no cover
    _SPELL = None


def _spell_fix(match):
    word = match.group(0)
    low = word.lower()
    if _SPELL is None or low in SPELL_TARGETS or not _SPELL.unknown([low]):
        return word
    squeezed = re.sub(r"(.)\1{2,}", r"\1", low)
    for cand_src in dict.fromkeys((low, squeezed)):
        cands = _SPELL.candidates(cand_src) or set()
        hits = sorted(c for c in cands if c in SPELL_TARGETS and c[0] == low[0])
        if hits:
            return hits[0]
    return word


# Slips that land on a real word ("end my lie", "stomach pan", "lot consciousness"): only fixed in a telling phrase.
_END_LIFE = re.compile(r"\b((?:end|ending|take|taking)\s+my\s+(?:own\s+)?)(lie|lif|lfe|lofe|lide|lfie|lief|ife|liffe+|lifff+e*)\b", re.I)
_BEFORE_CONSC = re.compile(r"\b(\w{2,6})(\s+consciousness)\b", re.I)
_PAIN_SLIP = re.compile(r"\b(chest|stomach|abdominal|abdomen|pelvic|belly|severe|unbearable|sharp|terrible|intense)\s+(pan|pin|pai|pn|pian|pian)\b", re.I)


def _lost_consciousness(m):
    w = m.group(1).lower()
    if w in {"loss", "lost", "the", "my", "her", "his", "of", "a", "on", "no", "in", "your", "their", "our", "and", "or"}:
        return m.group(0)
    return "lost" + m.group(2) if _distance(re.sub(r"(.)\1{2,}", r"\1\1", w), "lost", 2) <= 2 else m.group(0)


def fix_typos(text: str) -> str:
    """The text with slips in rule words repaired, for matching only."""
    text = _END_LIFE.sub(r"\1life", text)
    text = _BEFORE_CONSC.sub(_lost_consciousness, text)
    text = _PAIN_SLIP.sub(r"\1 pain", text)
    text = _SEVER.sub("severe", text)
    text = _CANT_BREATH.sub(r"\1 breathe", text)
    text = _PAIN_NEXT.sub(_chest_before_pain, text)
    text = re.sub(r"[^\W\d_]{4,}", _fix_word, text)
    return re.sub(r"[^\W\d_]{3,}", _spell_fix, text)
