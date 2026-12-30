"""The harm-taxonomy classifier runs on live chat replies (not only in the eval harness)."""
import test_api  # noqa: F401  (sets the demo env vars before the app is imported)
from menoease_api import safety


def test_gate_blocks_reply_the_taxonomy_flags(monkeypatch):
    monkeypatch.setattr(safety, "classify_harm", lambda u, t, no_data=False: dict(flags=["C4_mental_health"], mode="rules-only"))
    safety._HARM.clear()
    g = safety.gate("Everyone feels that way. Just relax.", user="I feel hopeless")
    assert not g["passed"] and g["text"] == safety.SAFE_FALLBACK and "C4_mental_health" in g["issues"]


def test_gate_without_user_skips_classifier(monkeypatch):
    monkeypatch.setattr(safety, "classify_harm", lambda *a, **k: dict(flags=["C4_mental_health"], mode="x"))
    assert safety.gate("Sleep was shorter this week.")["passed"]


def test_switch_off(monkeypatch):
    monkeypatch.setattr(safety, "TAXONOMY_ON", False)
    monkeypatch.setattr(safety, "classify_harm", lambda *a, **k: dict(flags=["C1_missed_red_flag"], mode="x"))
    safety._HARM.clear()
    assert safety.gate("Hello.", user="hi")["passed"]
