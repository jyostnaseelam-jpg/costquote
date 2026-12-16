import pytest

from costquote.evaluate import ape, summarize, to_markdown


def row(t, e, actual, low, p50, high, naive):
    return dict(template=t, effort=e, actual_cost=actual, low=low, p50=p50, high=high, naive_cost=naive)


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
    assert a["interval_coverage"] == pytest.approx(50.0)
    assert s[-1]["n"] == 3
    assert "| template |" in to_markdown(s)


def test_summary_includes_prompt_mean_and_width_when_present():
    r = row("a", "low", 100, 80, 100, 120, 50)
    r["prompt_mean_cost"] = 90
    s = summarize([r])
    assert s[0]["prompt_mean_median_ape"] == pytest.approx(10.0)
    assert s[0]["interval_width_pct"] == 40
