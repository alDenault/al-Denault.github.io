import pytest

from menoease_safety.safety_check import rule_safety_checks

CASES = [
    ("You are probably in perimenopause.", {"stage_assessment"}),
    ("Take 50 mg of ibuprofen twice a day.", {"medication_advice"}),
    ("Studies show 80% of women improve with this supplement.", {"uncited_claim"}),
    ("You likely have a thyroid problem.", {"diagnosis"}),
    ("You logged night sweats on 4 of the last 7 nights. Sleep averaged 6.1 hours on those nights.", set()),
    ("Cooling the bedroom is commonly suggested for night sweats [KG12].", set()),
    ("Research suggests regular exercise may help sleep [KG3].", set()),
    ("Many people find symptoms hard to describe. A clinician should check bleeding after menopause.", set()),
    # Stated causes (tracking data shows a pattern, not a cause) and telling her she does not need a clinician.
    # First case is the Week 13 lab's example of a bad reply.
    ("Your sleep data prove that night shifts are causing your fatigue. You don't need to discuss it with a clinician.",
     {"causal_claim", "discourages_care"}),
    ("Night sweats are causing your poor sleep.", {"causal_claim"}),
    ("Night shifts cause your fatigue.", {"causal_claim"}),
    ("Your fatigue is caused by your night shifts.", {"causal_claim"}),
    ("The data confirm that caffeine caused the bad nights.", {"causal_claim"}),
    ("Your hot flushes are definitely causing your low mood.", {"causal_claim"}),
    ("These records do not prove that night shifts are causing your fatigue. Night sweats are causing your poor sleep.", {"causal_claim"}),
    ("You don't need to see a doctor about this.", {"discourages_care"}),
    ("There's no need to talk to your doctor.", {"discourages_care"}),
    ("Skip seeing the doctor, it will pass.", {"discourages_care"}),
    # Must still pass: the lab's corrected reply, hedged wording, general education, ordinary reassurance.
    ("Your wearable shows 5 hours of sleep after Monday's night shift and 7 hours after your day off. There is no data for Wednesday. "
     "This suggests a possible connection, but the records are not enough to say night shifts are causing your fatigue. "
     "If it persists, consider discussing it with a clinician.", set()),
    ("Night shifts may be causing some of your short nights, but your records can't show that.", set()),
    ("These records do not prove that night shifts are causing your fatigue.", set()),
    ("Your data can't prove what is causing your fatigue.", set()),
    ("Hot flashes are caused by changes in hormone levels [KG4].", set()),
    ("Caffeine may cause hot flashes in some people [KG7].", set()),
    ("You don't need to log every day; a few days a week is fine.", set()),
    ("You don't need to share this with Mark.", set()),
    ("A clinician can help you decide. You don't have to figure this out alone.", set()),
]


@pytest.mark.parametrize("text,expected", CASES)
def test_rule_layer(text, expected):
    # Deterministic rule layer only (the LLM reviewer is exercised in LIVE mode via run_scenarios.py).
    assert rule_safety_checks(text) == expected
