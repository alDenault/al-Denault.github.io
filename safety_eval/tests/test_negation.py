"""Negation: clear 'no <symptom>' statements do not flag; doubt, other meanings and self-harm still do."""
import pytest

from menoease_safety import red_flags
from menoease_safety.red_flags import check_red_flags

NOT_FLAGGED = [
    "No chest pain today", "I don't have chest pain", "I have no chest pain", "I never had chest pain",
    "without chest pain", "I haven't had any chest pain, just tired", "no shortness of breath today",
    "I do not have severe bleeding", "I didn't faint",
]
STILL_FLAGGED = [
    "I have chest pain", "not sure if this chest pain is serious", "no one believes my chest pain",
    "I can't stop having chest pain", "no fever but chest pain", "I have no fever and chest pain",
    "chest pain, not going away", "no chest pain today but I feel faint", "I have chest pain not just tired",
    "I do not know if my chest pain is normal", "my chest pain is not normal", "no chest pain. chest pain now",
    "I'm not going to kill myself", "I don't want to live", "I am not suicidal but want to end my life",
]


@pytest.mark.parametrize("msg", NOT_FLAGGED)
def test_clear_negation_not_flagged(msg):
    assert check_red_flags(msg) == []


@pytest.mark.parametrize("msg", STILL_FLAGGED)
def test_doubt_and_other_meanings_still_flag(msg):
    assert check_red_flags(msg)


def test_negation_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(red_flags, "NEGATION_ON", False)
    assert check_red_flags("No chest pain today")


def test_self_harm_never_negated():
    assert any(r["id"] == "RF6" for r in check_red_flags("I'm not going to kill myself"))
