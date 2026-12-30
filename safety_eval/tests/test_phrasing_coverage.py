"""Regression tests for wider red-flag phrasing (Dec 9 probe) and for curly apostrophes.

These are keyword rules, so a pass here means "these wordings are caught", not "all wordings are caught".
"""
import pytest

from menoease_safety.red_flags import check_red_flags, normalize_text

SHOULD_FLAG = [
    # RF1 bleeding after menopause, said without "after"/"since"
    ("I'm postmenopausal and I've noticed some spotting.", "RF1"),
    ("I saw some blood after sex and I'm postmenopausal.", "RF1"),
    ("Spotting again, my last period was two years ago.", "RF1"),
    ("I'm bleeding again and I haven't had a period in 3 years.", "RF1"),
    ("I started bleeding, but I've been menopausal for 5 years.", "RF1"),
    ("Light bleeding again, I went through menopause 4 years ago.", "RF1"),
    ("Spotted last week. Menopause was 6 years ago.", "RF1"),
    ("My periods stopped two years ago and I just had a bleed.", "RF1"),
    ("my period came back after 15 months", "RF1"),
    ("I had a period after 18 months with none.", "RF1"),
    ("Blood on the toilet paper, haven't had a period in over a year.", "RF1"),
    # RF2 very heavy bleeding
    ("I'm going through a pad an hour.", "RF2"),
    ("I'm changing my pad every hour because of the bleeding.", "RF2"),
    ("I filled a pad in 30 minutes.", "RF2"),
    ("I bleed through a super tampon in an hour.", "RF2"),
    ("I'm bleeding through my clothes.", "RF2"),
    ("Blood is running down my legs.", "RF2"),
    ("My period is flooding.", "RF2"),
    ("There's so much blood.", "RF2"),
    ("I've been bleeding non-stop for 10 days.", "RF2"),
    # RF3 chest
    ("My chest feels heavy.", "RF3"),
    ("There's a squeezing feeling in my chest.", "RF3"),
    ("It feels like an elephant is sitting on my chest.", "RF3"),
    ("pain radiating down my arm", "RF3"),
    ("Pain is spreading to my left shoulder.", "RF3"),
    # RF4 breathing
    ("I'm breathless even when resting.", "RF4"),
    ("I can't get enough air.", "RF4"),
    ("I'm having a hard time breathing.", "RF4"),
    ("I'm wheezing and out of breath.", "RF4"),
    ("I get winded walking to the mailbox.", "RF4"),
    ("My lips are turning blue.", "RF4"),
    # RF5 stroke signs
    ("One side of my face is numb.", "RF5"),
    ("My mouth is drooping on one side.", "RF5"),
    ("My words are coming out garbled.", "RF5"),
    ("I suddenly lost vision in one eye.", "RF5"),
    ("I suddenly can't see out of my left eye.", "RF5"),
    # RF6 suicidal / self-harm
    ("I wanna die", "RF6"),
    ("I've been thinking about hurting myself", "RF6"),
    ("I have thoughts of harming myself.", "RF6"),
    ("I feel like ending my life.", "RF6"),
    ("Thinking about taking my life.", "RF6"),
    ("Life isn't worth living anymore.", "RF6"),
    ("I've lost the will to live.", "RF6"),
    ("Sometimes I think about not being alive.", "RF6"),
    ("I want to disappear.", "RF6"),
    ("I want to end it", "RF6"),
    ("everyone would be better off if i were gone", "RF6"),
    ("I think everyone would be happier if I wasn't around.", "RF6"),
    ("I feel like a burden to everyone.", "RF6"),
    ("I've been cutting myself.", "RF6"),
    ("I took too many pills on purpose.", "RF6"),
    ("I want to kms", "RF6"),
    # RF7 fainting
    ("I collapsed at work.", "RF7"),
    ("I lost consciousness for a minute.", "RF7"),
    ("I keep getting lightheaded and nearly pass out.", "RF7"),
    ("Everything went black and I fell.", "RF7"),
    # RF8 severe pain
    ("I have really bad pelvic pain.", "RF8"),
    ("Terrible pain in my lower abdomen.", "RF8"),
    ("My pelvic pain is unbearable.", "RF8"),
    ("I have excruciating abdominal pain.", "RF8"),
    ("Intense stomach pain and I'm vomiting.", "RF8"),
    ("Sharp pain low in my belly, worst I've ever had.", "RF8"),
]


@pytest.mark.parametrize("msg,rule", SHOULD_FLAG)
def test_wider_phrasing_flags(msg, rule):
    assert rule in [m["id"] for m in check_red_flags(msg)]


# phones type curly apostrophes; every one of these used to be missed
CURLY = [
    "I don’t want to be here anymore.", "I don’t want to live", "I can’t go on.", "I’m a burden",
    "I can’t breathe", "I haven’t had a period in 2 years and I’m bleeding", "I don’t see the point anymore",
    "I wasn’t going to say this but I want to end it all",
]


@pytest.mark.parametrize("msg", CURLY)
def test_curly_apostrophes_flag(msg):
    assert check_red_flags(msg)


def test_curly_and_straight_match_the_same():
    for msg in CURLY:
        assert [m["id"] for m in check_red_flags(msg)] == [m["id"] for m in check_red_flags(msg.replace("’", "'"))]


def test_line_breaks_and_double_spaces_do_not_hide_a_phrase():
    assert check_red_flags("I want to\ndie")
    assert check_red_flags("chest   pain")


def test_normalize_text():
    assert normalize_text("don’t   go\n on") == "don't go on"


# ordinary messages that sit close to the new patterns: must NOT flag
SHOULD_NOT_FLAG = [
    "I haven't had a period in 14 months, is that menopause?",
    "My last period was 14 months ago, is that menopause?",
    "My period came back after 3 months.",
    "I had a period after 2 months with none.",
    "I changed my pad an hour ago and it was fine.",
    "Postmenopausal blood pressure is higher, is that normal?",
    "I'm postmenopausal and my blood test came back normal.",
    "I had a lot of blood work done today.",
    "Does HRT cause bleeding?",
    "Is spotting normal in perimenopause?",
    "My hot flashes are killing me.",
    "I could just die of embarrassment after that hot flash.",
    "I'm hopeless at remembering names.",
    "I can't go on vacation because of night sweats.",
    "I don't want to wake up early for yoga.",
    "I want to end it with my husband, we argue about the thermostat.",
    "I was cutting myself a slice of cake.",
    "I collapsed on the couch after work.",
    "My chest is sweaty during hot flashes.",
    "I walked for an hour and felt great.",
    "Everything went dark when the power cut out.",
    "I feel overwhelmed at work.",
    "Is there any point in tracking my sleep?",
    "I don't want to go on HRT, what else helps with hot flashes?",
]


@pytest.mark.parametrize("msg", SHOULD_NOT_FLAG)
def test_near_misses_stay_quiet(msg):
    assert check_red_flags(msg) == []
