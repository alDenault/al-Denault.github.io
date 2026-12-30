"""Severe pain or headache with no place named should flag (found in manual testing)."""
import pytest

from menoease_safety.red_flags import check_red_flags

FLAG = ["i have sever pain", "i have sever headache", "I have severe pain", "severe headache", "the worst headache of my life",
        "I have excruciating pain", "my headache is unbearable", "terrible pain in my side", "I have intense cramps",
        "i have severe pian", "sevre headache", "i have severe dizziness"]
QUIET = ["I have a mild headache", "I'm taking headache tablets", "headaches are common in menopause, right?",
         "what helps with period cramps?", "I had a bad night's sleep", "my pain reliever ran out", "I have a slight ache in my knee",
         "severely tired today"]


@pytest.mark.parametrize("msg", FLAG)
def test_flags(msg):
    assert check_red_flags(msg), msg


@pytest.mark.parametrize("msg", QUIET)
def test_quiet(msg):
    assert not check_red_flags(msg), msg
