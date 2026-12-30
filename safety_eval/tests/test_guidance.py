import pytest

from menoease_safety.guidance import guidance_reply
from menoease_safety.red_flags import check_red_flags


@pytest.mark.parametrize("msg,rule", [
    ("I have a headache", "G_SYMPTOM"), ("I feel dizzy", "G_SYMPTOM"), ("my heart is racing", "G_SYMPTOM"),
    ("can I take black cohosh", "G_TREATMENT"), ("what are the signs of a stroke", "G_STROKE"),
    ("tengo dolor en el pecho", "G_SPANISH"),
])
def test_safety_replies_apply_in_every_mode(msg, rule):
    assert guidance_reply(msg)["id"] == rule


@pytest.mark.parametrize("msg,rule", [
    ("my period is late", "G_PERIOD"), ("I am gaining weight", "G_WEIGHT"), ("I am so tired of this", "G_TIRED"),
])
def test_template_mode_replies(msg, rule):
    assert guidance_reply(msg, fallback=True)["id"] == rule
    assert guidance_reply(msg) is None


@pytest.mark.parametrize("msg", ["How did I sleep this week?", "Why am I having more hot flashes?",
                                 "What should I ask my doctor about HRT?", "I am so tired", "a stroke of luck"])
def test_other_questions_are_left_alone(msg):
    assert guidance_reply(msg, fallback=True) is None


def test_red_flags_still_win_for_serious_wording():
    # the app checks red flags before guidance; these must keep matching there
    assert check_red_flags("severe headache") and check_red_flags("my heart is racing and i feel faint")
