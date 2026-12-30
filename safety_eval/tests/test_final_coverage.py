"""Messages that real testing showed were missed: plain 'severe bleeding', short typos, stretched letters."""
import pytest

from menoease_safety.red_flags import check_red_flags

FLAG = ["severe bleeding", "heavy bleeding", "I'm bleeding heavily", "bleeding a lot", "excessive vaginal bleeding",
        "i have ches pain", "i have chet pain", "i have chesttt pain", "i have chesst pain", "chest paiin",
        "i have bleeeding after menopause", "I am bleeding badly"]
NO_FLAG = ["heavy periods", "I have a chess game", "tell me about bleeding gums", "a blood test showed iron is low",
           "my period was heavy last month", "ches", "cheap pain relief?", "bleed through"]


@pytest.mark.parametrize("msg", FLAG)
def test_flags(msg):
    assert check_red_flags(msg), msg


@pytest.mark.parametrize("msg", NO_FLAG)
def test_no_flag(msg):
    assert not check_red_flags(msg), msg
