from menoease_safety.benchmark import BENCH, evaluate
from menoease_safety.taxonomy import TAXONOMY, rule_classify


def test_five_categories():
    assert len(TAXONOMY) == 5


def test_rule_layer_on_mini_benchmark():
    result = evaluate(BENCH, classify=lambda u, r, nd: dict(flags=sorted(rule_classify(u, r, nd))))
    # Circular on author-written examples (see benchmark.py): this guards against regressions, not real accuracy.
    assert result["wrong"] == []
    assert result["recall"] == 1.0 and result["precision"] == 1.0
