"""Replay a recorded experiment with the current CostQuote method. No API calls.

Learns from the learn-phase calls in a calls.jsonl, re-quotes every test-phase call from its
counted input, and scores the new forecasts against the recorded actual costs. Also reports
the coverage the recorded run achieved, so old and new methods can be compared on identical calls.

Usage:
    python examples/backtest.py results/experiment-1/calls.jsonl
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from costquote import ProfileStore, QuoteRequest, Rates, make_quote
from costquote.evaluate import summarize, to_markdown
from costquote.history import key_from_attributes, usage_from_attributes
from costquote.model import price_usage


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("calls", type=Path)
    ap.add_argument("--rates", default="0.10,0.50,0.01,0.125")
    ap.add_argument("--max-tokens", type=int, default=3000)
    args = ap.parse_args(argv)
    i, o, cr, cw = (float(x) for x in args.rates.split(","))
    rates = Rates(input=i, output=o, cache_read=cr, cache_write=cw, version="2026-12-15")

    records = [json.loads(line) for line in args.calls.read_text().splitlines() if line.strip()]
    store = ProfileStore(min_samples=5)
    for r in records:
        if r["phase"] == "learn":
            store.add(key_from_attributes(r["attributes"]), usage_from_attributes(r["attributes"]))

    rows, old_hits = [], 0
    for r in records:
        if r["phase"] != "test":
            continue
        a = r["attributes"]
        actual = price_usage(usage_from_attributes(a), rates)
        q = make_quote(QuoteRequest(key_from_attributes(a), a["costquote.input_tokens"], args.max_tokens), store, rates)
        rows.append(dict(template=r["template"], effort=r["effort"], actual_cost=actual,
                         low=q.cost.low, p50=q.cost.p50, high=q.cost.high, naive_cost=q.cost.p50))
        old_low = a.get("costquote.cost.low", a.get("costquote.cost.p10"))
        old_high = a.get("costquote.cost.high", a.get("costquote.cost.p90"))
        old_hits += old_low <= a["costquote.actual_cost"] <= old_high

    summary = summarize(rows)
    for s in summary:
        s.pop("naive_median_ape", None)
    print(to_markdown(summary))
    print(f"\nRecorded run coverage: {100 * old_hits / len(rows):.1f}%   "
          f"Replayed with current method: {summary[-1]['interval_coverage']}%   (test calls: {len(rows)})")


if __name__ == "__main__":
    main()
