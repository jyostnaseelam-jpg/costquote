"""Live accuracy experiment: how good are CostQuote's cost forecasts?

Design: 5 prompt templates x 2 effort levels x N inputs (default 20, so 200 calls).
In each template/effort group, the first half of the calls teach CostQuote (learn phase);
the second half are forecast without further learning and then run (test phase).
Every test forecast is compared with two baselines, both using counted input: a naive one (average
output length of all learn-phase calls on the model, the way simple cost calculators work) and a
per-prompt one (average output length of learn-phase calls with the same prompt and effort level).

Usage:
    export ANTHROPIC_API_KEY=...
    python examples/run_experiment.py --model claude-haiku-5-5 --out results/experiment-1
    python examples/run_experiment.py --dry-run --out /tmp/dry      # no API calls, fake usage

Safe to stop and rerun with the same --out: finished calls are kept and skipped.
Rates default to claude-haiku-5-5 list prices (USD per 1M tokens), checked Dec 15, 2026 on
https://platform.claude.com/docs/en/about-claude/pricing. Re-check before running.
For claude-sonnet-5-5 pass --rates 2,10,0.10,2.5 (same page, same date).
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from pathlib import Path
from types import SimpleNamespace

from costquote import ProfileKey, ProfileStore, Rates, UsageRecord, price_usage
from costquote import anthropic as cq_anthropic
from costquote.evaluate import summarize, to_markdown
from costquote.recorder import span_attributes

EFFORTS = ("low", "high")

# ---------------------------------------------------------------------------
# Prompt templates and deterministic inputs
# ---------------------------------------------------------------------------

PRODUCTS = ["mobile app", "web dashboard", "billing portal", "API", "desktop client", "smart thermostat"]
ISSUES = ["was charged twice this month", "cannot log in after the password reset",
          "sees a timeout when exporting reports", "wants to close the account",
          "gets error 502 on every upload", "was billed after cancelling",
          "lost access after changing email", "reports the sync stopped working overnight"]
TONES = ["", " This is urgent.", " Please help, nothing works.", " Not urgent, just curious."]
VENDORS = ["Acme Supplies", "Northwind Traders", "Globex Ltd", "Initech", "Umbrella Logistics"]
SENTENCES = [
    "The quarterly review showed steady growth in the northern region.",
    "Customer complaints fell after the new onboarding flow launched.",
    "Two senior engineers left the platform team in October.",
    "Cloud spending rose by a fifth, mostly from analytics workloads.",
    "The board approved a pilot for automated invoice processing.",
    "Support response times improved from nine hours to four.",
    "A security audit found three medium-risk issues, all since fixed.",
    "Marketing shifted budget from events to online campaigns.",
    "The mobile release slipped two weeks because of a payment bug.",
    "Partner referrals now account for a third of new contracts.",
]
POLICY = (
    "Travel policy, summary. Employees book economy class for flights under six hours and premium economy "
    "for longer flights. Hotels are capped at 220 dollars per night in major cities and 150 elsewhere. "
    "Meals are reimbursed up to 75 dollars per day with receipts. Rental cars require manager approval "
    "unless no public transport serves the destination. Expenses must be filed within 30 days of return. "
    "International trips need approval from a director two weeks in advance. Loyalty points stay with the "
    "employee. Upgrades paid by the employee are allowed if the base fare follows policy."
)
QUESTIONS = [
    "What class can I fly for a seven-hour flight?", "What is the hotel cap in a major city?",
    "How long do I have to file expenses?", "Do I need approval for a rental car?",
    "Who approves international trips and when?", "Can I keep loyalty points?",
    "What is the daily meal limit?", "Can I pay for my own upgrade?",
    "What is the hotel cap outside major cities?", "Is a receipt needed for meals?",
    "Can I book premium economy for a five-hour flight?", "Who keeps airline miles from work trips?",
    "Is a taxi allowed if a train serves the city?", "How far ahead must I request a trip to Tokyo?",
    "What happens if I file expenses after 40 days?", "Can I expense a 260 dollar hotel in Chicago?",
    "Do I need receipts for a 30 dollar lunch?", "Can I upgrade to business class with my own money?",
    "Is a hotel in a small town capped at 220 dollars?", "Who approves a rental car?",
]


def make_inputs(template: str, n: int, rng: random.Random) -> list[str]:
    out = []
    for i in range(n):
        if template == "triage":
            out.append(f"Customer on the {rng.choice(PRODUCTS)} {rng.choice(ISSUES)}.{rng.choice(TONES)}")
        elif template == "extract":
            amt = rng.randint(120, 98000) + rng.randint(0, 99) / 100
            out.append(f"INVOICE #{rng.randint(1000, 9999)} from {rng.choice(VENDORS)}, dated "
                       f"2026-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}. "
                       f"{rng.randint(1, 6)} line items. Amount due: {amt:,.2f} {rng.choice(['USD', 'EUR', 'GBP'])}.")
        elif template == "summarize":
            out.append(" ".join(rng.sample(SENTENCES, rng.randint(3, 9))))
        elif template == "qa":
            out.append(QUESTIONS[(i + rng.randrange(len(QUESTIONS))) % len(QUESTIONS)])
        elif template == "reasoning":
            a, b, c = rng.randint(120, 900), rng.randint(3, 12), rng.randint(2, 9)
            out.append(f"A warehouse holds {a} boxes. Each day {b} trucks each take {c} boxes, and every third "
                       f"day a delivery adds {b * c + rng.randint(5, 40)} boxes. After how many days does the "
                       f"warehouse first hold fewer than {a // 3} boxes? Show your steps briefly.")
    return out


def build_request(template: str, text: str, effort: str) -> dict:
    if template == "triage":
        system, user = "You triage support tickets.", (
            f"Classify into billing, technical, account or other. Give the label and one sentence why.\n\n{text}")
    elif template == "extract":
        system, user = "You extract fields as compact JSON.", (
            f"Extract vendor, date, total and currency from this invoice text as JSON.\n\n{text}")
    elif template == "summarize":
        system, user = "You write concise summaries.", f"Summarize in two or three sentences:\n\n{text}"
    elif template == "qa":
        system, user = f"Answer only from this policy.\n\n{POLICY}", text
    else:
        system, user = "You solve word problems.", text
    return dict(
        system=system,
        messages=[{"role": "user", "content": user}],
        max_tokens=3000,
        thinking={"type": "adaptive"},
        output_config={"effort": effort},
    )


TEMPLATES = ("triage", "extract", "summarize", "qa", "reasoning")

# ---------------------------------------------------------------------------
# Fake client for --dry-run
# ---------------------------------------------------------------------------


class _FakeMessages:
    def __init__(self, seed: int):
        self.rng = random.Random(seed)

    def count_tokens(self, **kw):
        n = sum(len(str(m["content"]).split()) for m in kw["messages"]) + len(str(kw.get("system", "")).split())
        return SimpleNamespace(input_tokens=int(n * 1.3) + 8)

    def create(self, **kw):
        n = self.count_tokens(**kw).input_tokens
        high = kw.get("output_config", {}).get("effort") == "high"
        think = self.rng.randint(80, 600) if high else self.rng.randint(0, 120)
        text = self.rng.randint(20, 200)
        return SimpleNamespace(usage={"input_tokens": n, "output_tokens": think + text,
                                      "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0,
                                      "output_tokens_details": {"thinking_tokens": think}})


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="claude-haiku-5-5")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--per-group", type=int, default=20, help="inputs per template/effort group (even number)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--rates", default="0.10,0.50,0.01,0.125",
                    help="input,output,cache_read,cache_write in USD per 1M tokens")
    ap.add_argument("--dry-run", action="store_true", help="fake client, no API calls")
    args = ap.parse_args(argv)

    i_rate, o_rate, cr_rate, cw_rate = (float(x) for x in args.rates.split(","))
    rates = Rates(input=i_rate, output=o_rate, cache_read=cr_rate, cache_write=cw_rate, version="2026-12-15")
    if args.dry_run:
        client = SimpleNamespace(messages=_FakeMessages(args.seed))
    else:
        import anthropic
        client = anthropic.Anthropic()

    args.out.mkdir(parents=True, exist_ok=True)
    log = args.out / "calls.jsonl"
    done = {}
    if log.exists():
        for line in log.read_text().splitlines():
            rec = json.loads(line)
            done[rec["call_id"]] = rec

    store = ProfileStore(min_samples=5)
    half = args.per_group // 2
    rng = random.Random(args.seed)
    plan = [(t, e, i, text) for t in TEMPLATES for e in EFFORTS
            for i, text in enumerate(make_inputs(t, args.per_group, random.Random(f"{args.seed}-{t}-{e}")))]
    rng.shuffle(plan)                       # mix groups so time-of-day effects spread evenly
    plan.sort(key=lambda p: p[2] >= half)   # all learn calls first, then all test calls

    total, new = len(plan), 0
    with log.open("a") as f:
        for n, (t, e, i, text) in enumerate(plan, 1):
            call_id = f"{t}|{e}|{i}"
            phase = "learn" if i < half else "test"
            template_id = f"{t}@1"
            if call_id in done:
                rec = done[call_id]
                if phase == "learn":
                    a = rec["attributes"]
                    store.add(ProfileKey("anthropic", args.model, template_id, e), UsageRecord(
                        a["gen_ai.usage.input_tokens"], a["gen_ai.usage.output_tokens"],
                        a["gen_ai.usage.cache_read.input_tokens"], a["gen_ai.usage.cache_write.input_tokens"],
                        a["gen_ai.usage.reasoning.output_tokens"]))
                continue
            req = build_request(t, text, e)
            try:
                if phase == "learn":
                    _, attrs = cq_anthropic.call_with_quote(client, store, rates, template_id, args.model, e, **req)
                else:
                    q = cq_anthropic.quote(client, store, rates, template_id, args.model, e, **req)
                    resp = client.messages.create(model=args.model, **req)
                    attrs = span_attributes(q, cq_anthropic.usage_record(resp.usage), rates)
            except Exception as ex:  # report and continue; rerun picks it up
                print(f"[skip] {call_id}: {ex}", file=sys.stderr)
                continue
            rec = {"call_id": call_id, "phase": phase, "template": t, "effort": e, "attributes": attrs}
            f.write(json.dumps(rec) + "\n")
            f.flush()
            done[call_id] = rec
            new += 1
            print(f"[{n}/{total}] {phase:5} {call_id:22} actual ${attrs['costquote.actual_cost']:.6f}  "
                  f"quote p50 ${attrs['costquote.cost.p50']:.6f} ({attrs['costquote.basis']})")

    # Naive baseline: counted input + average learn-phase output on this model, all at list prices.
    learn = [r["attributes"] for r in done.values() if r["phase"] == "learn"]
    avg_out = sum(a["gen_ai.usage.output_tokens"] for a in learn) / len(learn) if learn else 0
    group_out: dict[tuple, list[int]] = {}
    for r in done.values():
        if r["phase"] == "learn":
            group_out.setdefault((r["template"], r["effort"]), []).append(r["attributes"]["gen_ai.usage.output_tokens"])
    rows = []
    for r in done.values():
        if r["phase"] != "test":
            continue
        a = r["attributes"]
        naive = price_usage(UsageRecord(a["costquote.input_tokens"], round(avg_out)), rates)
        outs = group_out.get((r["template"], r["effort"]), [avg_out])
        prompt_mean = price_usage(UsageRecord(a["costquote.input_tokens"], round(sum(outs) / len(outs))), rates)
        rows.append(dict(template=r["template"], effort=r["effort"], actual_cost=a["costquote.actual_cost"],
                         low=a.get("costquote.cost.low", a.get("costquote.cost.p10")), p50=a["costquote.cost.p50"],
                         high=a.get("costquote.cost.high", a.get("costquote.cost.p90")),
                         naive_cost=naive, prompt_mean_cost=prompt_mean, basis=a["costquote.basis"]))
    if not rows:
        print("No test-phase calls yet.")
        return
    summary = summarize(rows)
    with (args.out / "summary.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0]))
        w.writeheader()
        w.writerows(summary)
    spent = sum(r["attributes"]["costquote.actual_cost"] for r in done.values())
    md = (f"# CostQuote accuracy experiment\n\nModel: {args.model}. Calls: {len(done)} "
          f"({len(learn)} learn, {len(rows)} test). Total cost: ${spent:.4f}. "
          f"{'DRY RUN, fake data. ' if args.dry_run else ''}\n\n" + to_markdown(summary) + "\n")
    (args.out / "summary.md").write_text(md)
    print("\n" + md)
    print(f"New calls this run: {new}. Files: {log}, {args.out / 'summary.md'}, {args.out / 'summary.csv'}")


if __name__ == "__main__":
    main()
