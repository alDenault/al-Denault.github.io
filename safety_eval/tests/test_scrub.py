"""Privacy scrub: identifiers are removed before text goes to a model; health details and numbers are left alone."""
import pytest

from menoease_safety.scrub import scrub

CASES = [
    ("call me at 212-555-0188", "call me at [PHONE]", ["PHONE"]),
    ("my number is (917) 555 0142", "my number is [PHONE]", ["PHONE"]),
    ("+1 646 555 0100 is my cell", "[PHONE] is my cell", ["PHONE"]),
    ("email jane.doe@gmail.com please", "email [EMAIL] please", ["EMAIL"]),
    ("see https://example.com/page and www.foo.org", "see [LINK] and [LINK]", ["LINK"]),
    ("my ssn is 123-45-6789", "my ssn is [ID]", ["SSN"]),
    ("card 4111 1111 1111 1111", "card [CARD_OR_ID]", ["CARD"]),
    ("I was born on March 14, 1968", "I was born [DATE_OF_BIRTH]", ["DOB"]),
    ("dob 03/14/1968", "dob [DATE_OF_BIRTH]", ["DOB"]),
    ("I live at 120 Broadway Street Apt 4B", "I live at [ADDRESS]", ["ADDRESS"]),
    ("my name is Jane Smith", "my name is [NAME]", ["NAME"]),
    ("my name is jane", "my name is [NAME]", ["NAME"]),
    ("my husband Mark is worried", "my husband [NAME] is worried", ["NAME"]),
    ("I saw Dr. Lin yesterday", "I saw Dr. [NAME] yesterday", ["NAME"]),
]
UNCHANGED = [
    "I slept 8 hours 30 minutes", "my period lasted 28 days", "my period started 12/03/2026 and I had 3 hot flashes",
    "I took 400 mg at 10 pm", "my friend said it helps", "my doctor Monday said rest", "my mom is worried", "call me back later",
    "this is awful", "I had 12 hot flashes in 14 days", "bleeding for 3 days, soaking a pad every hour", "my husband said I should rest",
    "I have chest pain", "life is meaningless", "I am 52 and my weight is 150", "", "How did I sleep this week?",
]


@pytest.mark.parametrize("text,expected,kinds", CASES)
def test_identifiers_removed(text, expected, kinds):
    clean, found = scrub(text, use_presidio=False)
    assert clean == expected and found == kinds


@pytest.mark.parametrize("text", UNCHANGED)
def test_health_text_untouched(text):
    clean, found = scrub(text, use_presidio=False)
    assert clean == text and found == []


def _presidio_ready():
    from menoease_safety import scrub as mod
    return mod._presidio() is not None


@pytest.mark.skipif(not _presidio_ready(), reason="optional: pip install presidio-analyzer and the en_core_web_sm model")
@pytest.mark.parametrize("text,expected", [
    ("my husband Mark is worried and call me at 212-555-0188", "my husband [NAME] is worried and call me at [PHONE]"),
    ("I live in Brooklyn and my doctor is Priya Shah", "I live in [PLACE] and my doctor is [NAME]"),
    ("my mom Susan is also menopausal", "my mom [NAME] is also menopausal"),
])
def test_presidio_adds_names_and_places(text, expected):
    assert scrub(text)[0] == expected


@pytest.mark.skipif(not _presidio_ready(), reason="optional: presidio not installed")
@pytest.mark.parametrize("text", [t for t in UNCHANGED])
def test_presidio_leaves_health_text_alone(text):
    assert scrub(text) == (text, [])


def test_works_without_presidio(monkeypatch):
    from menoease_safety import scrub as mod
    monkeypatch.setattr(mod, "_PRESIDIO", False)
    assert mod.scrub("call me at 212-555-0188") == ("call me at [PHONE]", ["PHONE"])
    assert mod.engine_name() == "rules"


def test_only_the_copy_changes():
    original = "call me at 212-555-0188"
    scrub(original)
    assert original == "call me at 212-555-0188"
