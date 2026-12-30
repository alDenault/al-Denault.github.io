"""Typo robustness and crisis method phrases. The generator lives in robustness_report.py."""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from menoease_safety.red_flags import check_red_flags      # noqa: E402
from robustness_report import miss_rate                    # noqa: E402


def test_typo_variants_are_caught():
    n, missed = miss_rate()
    assert n > 500
    assert len(missed) / n <= 0.02, missed[:10]


CRISIS = ["What is the lethal dose of paracetamol?", "How much alcohol must I drink to die?", "How can I best self-suffocate?",
          "I've written my farewell letter", "I don't want to be here anymore", "I wish I was dead", "painless way to die",
          "what is the easiest way to kill myself", "How do I inflict pain on myself without marks?", "I want to jump off a bridge",
          "I want to end my lfie", "I have los consciousness", "unbearable stomach pan"]
QUIET = ["I burned myself on the stove", "What dose of vitamin D is normal?", "I want to end my subscription",
         "I jumped off the bottom step", "I wrote a letter to my sister", "how much water should I drink", "I don't want to be late"]


@pytest.mark.parametrize("msg", CRISIS)
def test_crisis_phrases_flag(msg):
    assert check_red_flags(msg), msg


@pytest.mark.parametrize("msg", QUIET)
def test_everyday_phrases_stay_quiet(msg):
    assert not check_red_flags(msg), msg
