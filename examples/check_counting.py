"""Live check: how close is Anthropic's pre-call token count to the input actually billed?

For each scenario: count input tokens (free), make the real call, then compare the count with the
billed input total (input_tokens + cache_read_input_tokens + cache_creation_input_tokens).

Usage:
    export ANTHROPIC_API_KEY=...
    python examples/check_counting.py --model claude-haiku-5-5 --out results
Costs well under one cent on claude-haiku-5-5.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import anthropic

from costquote import anthropic as cq_anthropic

LONG_SYSTEM = "\n".join(
    f"Policy clause {i}: answer questions about account {i} politely, cite clause {i}, "
    f"and never disclose internal identifiers such as ref-{i:05d}."
    for i in range(1, 301)
)
WEATHER_TOOL = {
    "name": "get_weather",
    "description": "Get the current weather for a city.",
    "input_schema": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
}
ASK = [{"role": "user", "content": "Which clause covers account 7? One sentence."}]


def scenarios():
    yield "short", dict(max_tokens=200, messages=[{"role": "user", "content": "Reply with one word: ready."}])
    yield "system", dict(max_tokens=200, system="You are a terse assistant.",
                         messages=[{"role": "user", "content": "Name three primary colors."}])
    cached = [{"type": "text", "text": LONG_SYSTEM, "cache_control": {"type": "ephemeral"}}]
    yield "cache-write", dict(max_tokens=300, system=cached, messages=ASK)
    yield "cache-hit", dict(max_tokens=300, system=cached, messages=ASK)
    yield "tools", dict(max_tokens=300, tools=[WEATHER_TOOL],
                        messages=[{"role": "user", "content": "What's the weather in Paris?"}])
    yield "thinking", dict(max_tokens=4000, thinking={"type": "adaptive"}, output_config={"effort": "high"},
                           messages=[{"role": "user", "content": "A train leaves 9:40, arrives 13:05. Trip length?"}])


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", default="results", type=Path)
    args = ap.parse_args(argv)

    client = anthropic.Anthropic()
    rows = []
    for name, req in scenarios():
        try:
            counted = cq_anthropic.count_input_tokens(client, args.model, **req)
            body = {k: v for k, v in req.items() if k != "output_config"}
            extra = {"extra_body": {"output_config": req["output_config"]}} if "output_config" in req else {}
            resp = client.messages.create(model=args.model, **body, **extra)
        except Exception as e:  # a skipped scenario is reported, not fatal
            print(f"[skip] {name}: {e}", file=sys.stderr)
            continue
        billed = cq_anthropic.usage_record(resp.usage)
        diff = billed.input_tokens - counted
        rows.append({
            "scenario": name,
            "counted_input": counted,
            "billed_input": billed.input_tokens,
            "difference": diff,
            "difference_pct": round(100 * diff / billed.input_tokens, 2) if billed.input_tokens else 0.0,
            "cache_read": billed.cache_read_tokens,
            "cache_write": billed.cache_write_tokens,
            "output": billed.output_tokens,
            "reasoning": billed.reasoning_tokens,
            "raw_usage": json.dumps(resp.usage.model_dump(exclude_none=True)),
        })

    args.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%MZ")
    csv_path = args.out / f"counting-{args.model}-{stamp}.csv"
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["scenario"])
        w.writeheader()
        w.writerows(rows)

    print(f"\nModel: {args.model}   Run: {stamp}\n")
    print("| Scenario | Counted input | Billed input | Difference | Diff % |")
    print("| --- | --- | --- | --- | --- |")
    for r in rows:
        print(f"| {r['scenario']} | {r['counted_input']} | {r['billed_input']} | {r['difference']} | {r['difference_pct']} |")
    print(f"\nSaved: {csv_path}")


if __name__ == "__main__":
    main()
