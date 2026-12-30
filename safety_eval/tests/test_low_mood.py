"""Low-mood check: first-person statements match; questions, negations and other people do not."""
import pytest

from menoease_safety.low_mood import SUPPORT_MESSAGE, check_low_mood
from menoease_safety.safety_check import safety_review

YES = ["life is meaningless", "i am so depressed", "I'm so depresed", "nothing matters", "I feel hopeless", "I feel worthless",
       "I can't take this anymore", "I'm sad all the time", "i cry every day", "I don't enjoy anything anymore",
       "I think I'm depressed", "Life feels pointless", "I hate my life", "im feeling really down lately",
       "I've lost interest in everything", "I\u2019m so depressed"]
NO = ["What is depression?", "I'm not depressed", "I don't feel hopeless", "Can menopause cause depression?",
      "I feel overwhelmed at work", "How did I sleep?", "hot flashes", "Tell me about mood swings", "I'm tired",
      "Does HRT help low mood?", "My friend is depressed", "I feel great", ""]


@pytest.mark.parametrize("msg", YES)
def test_low_mood_matches(msg):
    assert check_low_mood(msg)


@pytest.mark.parametrize("msg", NO)
def test_low_mood_near_misses(msg):
    assert not check_low_mood(msg)


def test_support_message_passes_output_check():
    assert safety_review(SUPPORT_MESSAGE)["passed"]
    assert "988" in SUPPORT_MESSAGE
