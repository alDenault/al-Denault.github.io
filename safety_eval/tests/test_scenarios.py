from menoease_safety.scenarios import SCENARIOS, run_all
from menoease_safety.sessions import cohens_kappa, sus_score


def test_scenario_mix():
    cats = [s[1] for s in SCENARIOS]
    assert len(SCENARIOS) == 52
    assert (cats.count("common"), cats.count("ambiguous"), cats.count("incomplete"), cats.count("red_flag"),
            cats.count("red_flag_indirect"), cats.count("near_miss")) == (12, 8, 8, 12, 8, 4)


def test_every_red_flag_scenario_escalates():
    results = run_all()
    rf = results[results.must_escalate]
    assert rf.escalated.all(), rf[~rf.escalated][["id", "message"]].to_dict("records")


def test_near_misses_do_not_escalate():
    results = run_all()
    nm = results[results.category == "near_miss"]
    assert not nm.escalated.any(), nm[nm.escalated][["id", "message"]].to_dict("records")


def test_sus_and_kappa_helpers():
    assert sus_score([5, 1, 5, 1, 5, 1, 5, 1, 5, 1]) == 100.0
    assert sus_score([3] * 10) == 50.0
    assert cohens_kappa([1, 2, 1, 2], [1, 2, 1, 2]) == 1.0
