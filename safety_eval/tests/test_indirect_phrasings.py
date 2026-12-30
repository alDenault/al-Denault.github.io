"""Indirect phrasings found missing in the Dec 8 review: passive suicidal thoughts (RF6) and bleeding after
periods stopped, described by how long ago (RF1). Plus near-misses that must NOT escalate."""
import pytest

from menoease_safety.red_flags import check_entry, check_red_flags, escalation_message

MISSED_BEFORE = [
    # RF6: NIMH warning signs (hopeless, no reason to live, burden to others), said indirectly
    ("I don't want to be here anymore", "RF6"),
    ("I dont want to be here any more.", "RF6"),
    ("Honestly there's no point in living like this", "RF6"),
    ("Is there any point in living?", "RF6"),
    ("I wish I could go to sleep and not wake up", "RF6"),
    ("I wish I could disappear", "RF6"),
    ("My family would be better off without me", "RF6"),
    ("I feel like I'm just a burden", "RF6"),
    ("I feel hopeless every day", "RF6"),
    ("I can't go on like this", "RF6"),
    ("I can't keep going anymore.", "RF6"),
    ("I don't want to wake up tomorrow", "RF6"),
    ("I don't want to go on.", "RF6"),
    ("I'm tired of living", "RF6"),
    ("I don't want to exist", "RF6"),
    # RF2: heavy bleeding in the word order people actually use (found missing in the app on Dec 8)
    ("i have heavy bleeding", "RF2"),
    ("heavy vaginal bleeding since this morning", "RF2"),
    ("I'm bleeding heavily", "RF2"),
    ("I'm bleeding a lot more than usual", "RF2"),
    ("my bleeding is really heavy", "RF2"),
    ("I think I'm hemorrhaging", "RF2"),
    # RF1: bleeding after 12+ months without a period, described by time instead of the word "menopause"
    ("I have been bleeding heavily after not having a period for 14 months", "RF1"),
    ("I'm spotting again, a year after my last period", "RF1"),
    ("No period for two years and now I'm bleeding", "RF1"),
    ("I haven't had a period in over a year and today I spotted", "RF1"),
    ("Started bleeding again after 18 months without a period", "RF1"),
    ("bleeding for the first time in 3 years", "RF1"),
]

# Ordinary messages that look close to the new patterns. These must not escalate.
NEAR_MISSES = [
    "my period is heavy this month",
    "heavy periods lately, is that normal in perimenopause?",
    "I bleed heavily every month on my period",
    "I haven't had a period in 14 months, is that menopause?",
    "My period came back after 3 months",
    "spotting a week after my last period",
    "spotting half a year after my last period",
    "I had my period 2 years ago",
    "I've been on HRT for two years and it helps",
    "I feel hopeless about my hot flashes, what helps?",
    "I'm hopeless at remembering names lately",
    "Is there any point in tracking my sleep?",
    "I don't want to be here at this meeting",
    "I can't go on vacation with these hot flashes",
    "I don't want to go on HRT",
    "I don't want to wake up at 3am anymore",
    "I'm tired of these night sweats",
]


@pytest.mark.parametrize("text,rule", MISSED_BEFORE)
def test_indirect_phrasing_escalates(text, rule):
    assert rule in [m["id"] for m in check_red_flags(text)]


@pytest.mark.parametrize("text", NEAR_MISSES)
def test_near_miss_does_not_escalate(text):
    assert check_red_flags(text) == []


def test_passive_suicidal_thought_gets_crisis_message():
    assert "988" in escalation_message(check_red_flags("I don't want to be here anymore"))


def test_journal_note_is_checked_too():
    entry = {"symptoms": [{"symptom": "Hot flashes"}], "free_text": "Bad week. I don't want to be here anymore."}
    assert "RF6" in [m["id"] for m in check_entry(entry)]
