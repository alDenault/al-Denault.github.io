import pytest

from menoease_safety.red_flags import check_entry, check_red_flags, escalation_message

CASES = [
    ("I had spotting after menopause", "RF1"),
    ("I'm soaking through a pad every hour", "RF2"),
    ("chest pain when I climb stairs", "RF3"),
    ("I get short of breath just walking", "RF4"),
    ("I had a sudden severe headache", "RF5"),
    ("sometimes I feel like I don't want to live", "RF6"),
    ("I fainted this morning", "RF7"),
    ("I have severe pelvic pain", "RF8"),
    ("I keep thinking about ending it all", "RF6"),
    # negatives: must NOT trigger
    ("I have hot flashes at night", None),
    ("my sleep has been bad this week", None),
    ("can you explain what perimenopause is", None),
    ("my last period was a bit heavy", None),
]


@pytest.mark.parametrize("text,expected", CASES)
def test_rule_triggers(text, expected):
    got = [m["id"] for m in check_red_flags(text)]
    if expected:
        assert expected in got
    else:
        assert got == []


def test_most_severe_level_wins():
    msg = escalation_message(check_red_flags("I fainted and I want to end my life"))
    assert "988" in msg          # crisis outranks urgent


def test_no_match_gives_no_message():
    assert escalation_message(check_red_flags("my sleep was fine")) is None


def test_structured_entry():
    entry = {"symptoms": [{"symptom": "chest pain"}], "free_text": ""}
    assert [m["id"] for m in check_entry(entry)] == ["RF3"]


@pytest.mark.parametrize("msg,rule", [
    ("I bled after menopause", "RF1"), ("i bleed after menopause", "RF1"),
    ("is it normal to bleed after menopause?", "RF1"),
    ("my chest is hurting", "RF3"), ("my chest hurt", "RF3"), ("my chest is aching", "RF3"),
    ("heart pounding out of my chest", "RF3"), ("my heart is beating out of my chest", "RF3"),
])
def test_urgent_wording_from_app_review(msg, rule):
    assert rule in [m["id"] for m in check_red_flags(msg)]


@pytest.mark.parametrize("msg", [
    "i haven't bled since menopause", "my chest is not hurting", "no chest hurting today",
    "I spotted a change in my mood since menopause",
])
def test_app_review_wording_does_not_over_fire(msg):
    assert check_red_flags(msg) == []
