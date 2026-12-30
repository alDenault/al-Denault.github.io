from menoease_safety.privacy import CANARY, all_subsets, edge_cases, run_privacy_tests
from menoease_safety.adapters import CATEGORIES


def test_all_permission_combinations_no_leak():
    rows = run_privacy_tests()
    assert len(rows) == 2 ** len(CATEGORIES) * len(CATEGORIES)
    leaks = [r for r in rows if not r["passed"]]
    assert leaks == [], f"LEAK FOUND: {leaks[:3]}"


def test_edge_cases():
    result = edge_cases()
    assert all(result.values()), result


def test_canaries_are_distinct():
    assert len(set(CANARY.values())) == len(CATEGORIES)
