import pytest

from costquote.evaluate import ape, summarize, to_markdown


def row(t, e, actual, p10, p50, p90, naive):
    return dict(template=t, effort=e, actual_cost=actual, p10=p10, p50=p50, p90=p90, naive_cost=naive)


def test_ape():
    assert ape(90, 100) == pytest.approx(10)
    assert ape(110, 100) == pytest.approx(10)
    assert ape(5, 0) == 0


def test_summary_groups_and_overall():
    rows = [row("a", "low", 100, 80, 100, 120, 50),
            row("a", "low", 200, 80, 100, 120, 50),
            row("b", "high", 100, 90, 95, 110, 100)]
    s = summarize(rows)
    assert [x["template"] for x in s] == ["a", "b", "ALL"]
    a = s[0]
    assert a["n"] == 2
    assert a["costquote_median_ape"] == pytest.approx(25.0)   # errors 0% and 50%
    assert a["naive_median_ape"] == pytest.approx(62.5)       # errors 50% and 75%
    assert a["coverage_p10_p90"] == pytest.approx(50.0)
    assert s[-1]["n"] == 3
    assert "| template |" in to_markdown(s)
