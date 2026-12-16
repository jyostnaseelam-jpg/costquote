"""Score forecasts against actual costs.

Metrics per group (and overall):
  median APE   median absolute percentage error of a point forecast against actual cost
  coverage     share of calls whose actual cost fell inside the forecast interval [low, high]
  bias         median signed error, positive when forecasts were too low
"""

from __future__ import annotations

from collections import defaultdict
from statistics import median


def ape(predicted: float, actual: float) -> float:
    return abs(actual - predicted) / actual * 100 if actual else 0.0


def signed_pct(predicted: float, actual: float) -> float:
    return (actual - predicted) / actual * 100 if actual else 0.0


def summarize(rows: list[dict], group_by=("template", "effort")) -> list[dict]:
    """rows need: actual_cost, low, p50, high, naive_cost, plus the group_by fields."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[tuple(r[g] for g in group_by)].append(r)
        groups[("ALL",) * len(group_by)].append(r)

    out = []
    for key in sorted(groups, key=lambda k: (k[0] == "ALL", k)):
        rs = groups[key]
        out.append({
            **dict(zip(group_by, key)),
            "n": len(rs),
            "costquote_median_ape": round(median(ape(r["p50"], r["actual_cost"]) for r in rs), 1),
            "naive_median_ape": round(median(ape(r["naive_cost"], r["actual_cost"]) for r in rs), 1),
            **({"prompt_mean_median_ape": round(median(ape(r["prompt_mean_cost"], r["actual_cost"]) for r in rs), 1)}
               if all("prompt_mean_cost" in r for r in rs) else {}),
            "interval_coverage": round(100 * sum(r["low"] <= r["actual_cost"] <= r["high"] for r in rs) / len(rs), 1),
            "costquote_bias": round(median(signed_pct(r["p50"], r["actual_cost"]) for r in rs), 1),
            "interval_width_pct": round(median((r["high"] - r["low"]) / r["p50"] * 100 if r["p50"] else 0 for r in rs)),
        })
    return out


def to_markdown(summary: list[dict]) -> str:
    cols = list(summary[0])
    lines = ["| " + " | ".join(cols) + " |", "|" + " --- |" * len(cols)]
    lines += ["| " + " | ".join(str(s[c]) for c in cols) + " |" for s in summary]
    return "\n".join(lines)
