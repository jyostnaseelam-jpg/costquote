# CostQuote results

CostQuote's 80% cost intervals were honest on fresh data for two models (86% and 81% of 200 held-out calls each), its median forecast was about as accurate as a per-prompt average, and the experiments show why LLM cost has to be forecast as a range: the same prompt sometimes reasons and sometimes does not.

All numbers on this page come from [`results-tables.md`](results-tables.md), which `examples/make_report.py` regenerates from the raw call logs in [`results/`](../results). Experiments ran on December 15–16, 2026 against the Anthropic Messages API (Python SDK 2.21.0).

## What was tested

1. **Can input be known before a call?** Anthropic's free token-counting endpoint was compared with billed input in 6 scenarios: short prompt, system prompt, cache write, cache hit, tools and adaptive thinking.
2. **How accurate are CostQuote's forecasts?** Five prompt types (triage, extraction, summarization, policy QA, multi-step math word problems, labelled `reasoning` in the charts) at two reasoning levels (`low`, `high`). In each group, the first half of the calls taught CostQuote and the second half were forecast with learning frozen, then run.

| Run | Model | Calls (learn + test) | API cost |
| --- | --- | --- | --- |
| Token counting check | claude-haiku-5-5 | 6 | under $0.01 |
| Experiment 1 (pilot) | claude-haiku-5-5 | 100 + 100 | $0.031 |
| Experiment 2 | claude-haiku-5-5 | 200 + 200 | $0.062 |
| Experiment 2 | claude-sonnet-5-5 | 200 + 200 | $0.911 |

Experiment 2's expectations were written down before it ran: interval coverage between 75% and 90% for each model, a median forecast about as accurate as a per-prompt average, and reasoning that switches on and off. All three were met.

## How a forecast is made

For a new request, CostQuote counts its input tokens, takes past calls with the same provider, model, prompt (`gen_ai.prompt.name`) and reasoning level (`gen_ai.request.reasoning.level`), reprices each one at the new input size, and reports the median plus a distribution-free prediction interval: for n past calls sorted by cost, the interval [x<sub>k</sub>, x<sub>n+1−k</sub>] contains the next call with probability (n + 1 − 2k) / (n + 1). With 20 past calls that is [x<sub>2</sub>, x<sub>19</sub>], nominal coverage 17/21 = 81%.

## Results

| Measure, test calls | Haiku 5.5 (Exp. 2) | Sonnet 5.5 (Exp. 2) |
| --- | --- | --- |
| Interval coverage, nominal 81% (95% CI) | 86% (81–90%) | 81% (75–86%) |
| CostQuote median error | 13.3% | 11.8% |
| Per-prompt average, median error | 15.8% | 16.8% |
| Global average, median error | 243.3% | 135.6% |
| Median interval width, share of median | 62% | 64% |

![Interval coverage per prompt and reasoning level](figures/coverage.png)

![Share of calls that used reasoning](figures/reasoning.png)

## Findings

1. **Input cost is knowable before the call.** The token-counting endpoint matched billed input exactly in all 6 scenarios, including caching, tools and thinking.
2. **Output cost is not a single number.** At `high`, the same prompt reasoned in some calls and not others: Haiku triage 14 of 40, summarize 12 of 40, QA 9 of 40; Sonnet QA 15 of 40, triage 11 of 40. In those groups, the median call that reasoned cost 1.3 to 3.0 times as much as the median call that did not.
3. **The reasoning level does not determine cost.** Math word problems at `low` reasoned in 40 of 40 calls on Haiku and 0 of 40 on Sonnet.
4. **Per-prompt history is what makes forecasts usable.** A global average was off by 136–243%; history grouped by prompt brought the median error to 12–17%.
5. **Honest intervals are achievable with modest history.** With 20 past calls per prompt, coverage was 86% and 81% against a nominal 81%. In the pilot, plain percentiles of 10 calls covered only 75%; that result led to the change to prediction intervals.

## Limitations

- **One provider, two models, synthetic prompts.** Five prompt types with short outputs; other providers and production workloads may behave differently.
- **Cost is list price times reported usage**, not reconciled against invoices.
- **Caching was tested only in the counting check;** the accuracy experiments had no cache hits.
- **Learn calls always ran before test calls.** Two groups were cheaper in the test phase than in the learn phase (Haiku math word problems at `low`: 50% coverage, 8 of 10 misses below the interval; Sonnet triage at `high`: 60%, reasoning in 10 of 20 learn calls but 1 of 20 test calls). Drift over time cannot be separated from chance in this design.
- **The pilot replay is in-sample.** Replaying Experiment 1 with prediction intervals raised coverage from 75% to 88%, but the method was chosen after seeing that data; Experiment 2 is the out-of-sample test.

## Reproduce

```bash
pip install -e ".[dev,anthropic,report]"
export ANTHROPIC_API_KEY=...
python examples/check_counting.py --model claude-haiku-5-5 --out results
python examples/run_experiment.py --model claude-haiku-5-5 --per-group 40 --seed 11 --out results/experiment-2-haiku
python examples/run_experiment.py --model claude-sonnet-5-5 --per-group 40 --seed 11 --rates 2,10,0.10,2.5 --out results/experiment-2-sonnet
python examples/make_report.py
```

Prices used: claude-haiku-5-5 $0.10 input, $0.50 output, $0.01 cache read, $0.125 cache write; claude-sonnet-5-5 $2, $10, $0.10, $2.50 (USD per million tokens, [Anthropic pricing](https://platform.claude.com/docs/en/about-claude/pricing), checked December 15, 2026).
