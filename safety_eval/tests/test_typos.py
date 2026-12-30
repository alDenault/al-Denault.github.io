"""Typing slips must not hide a red flag, and real words must never be rewritten into one."""
import pytest

from menoease_safety.red_flags import check_red_flags
from menoease_safety.typos import ALIASES, REAL_WORDS_NEAR_VOCAB, VOCAB, fix_typos

SLIPS = [
    ("i have sever abdomin pain", "RF8"),            # the message that slipped through on Dec 9
    ("i have sever stomch pain", "RF8"),
    ("excrutiating pain in my belly", "RF8"),
    ("I have really bad pelvic pian", "RF8"),
    ("I have chets pain", "RF3"),
    ("chest paen when I walk", "RF3"),
    ("I have chest presure", "RF3"),
    ("i cant breath", "RF4"),
    ("I can't breath at night", "RF4"),
    ("shortnes of breath on the stairs", "RF4"),
    ("I want to kill myslef", "RF6"),
    ("I feel sucidal", "RF6"),
    ("I want to hurt myslef", "RF6"),
    ("I fainded this morning", "RF7"),
    ("I've been bleading after menopause for two weeks", "RF1"),
    ("I had a sudden severe hedache", "RF5"),
]


@pytest.mark.parametrize("msg,rule", SLIPS)
def test_typing_slips_still_flag(msg, rule):
    assert rule in [m["id"] for m in check_red_flags(msg)]


QUIET = [
    "I'm shaking after my coffee.",
    "My dogs are breeding.",
    "My phone keeps dropping calls.",
    "I sever ties with people who stress me out.",
    "The phone is blending my photos.",
    "I took a deep breath and relaxed.",
    "I felt dizzy and shaky after standing up quickly.",
    "My pelvis feels stiff after yoga.",
    "I'm going to the pharmacy for headaches tablets.",
]


@pytest.mark.parametrize("msg", QUIET)
def test_real_words_do_not_become_red_flags(msg):
    assert check_red_flags(msg) == []


def test_real_words_near_rule_words_are_left_alone():
    for word in ("shaking", "breeding", "dropping", "breath", "pelvis", "severed", "headaches"):
        assert fix_typos(word) == word


def test_rule_words_and_short_words_are_left_alone():
    assert fix_typos("chest pain and bleeding") == "chest pain and bleeding"
    assert fix_typos("fain clot cots") == "fain clot cots"      # 4 letters or fewer: no guessing


def test_only_matching_text_is_changed_not_user_text():
    msg = "i have sever abdomin pain"
    check_red_flags(msg)
    assert msg == "i have sever abdomin pain"


def test_vocabulary_lists_are_consistent():
    assert not VOCAB & REAL_WORDS_NEAR_VOCAB
    assert all(len(w) >= 5 for w in VOCAB)
    assert set(ALIASES.values()) & VOCAB


@pytest.mark.parametrize("msg", ["i have seve pain", "i have sevre pain", "i have sever pain"])
def test_misspelled_severe_pain_is_flagged(msg):
    assert "RF8" in [m["id"] for m in check_red_flags(msg)]
