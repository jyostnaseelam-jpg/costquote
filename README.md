# CostQuote

Forecast the cost of an LLM call before it runs, and record it next to the actual cost in OpenTelemetry traces.

OpenTelemetry is standardizing how the **actual** cost of an LLM call is recorded ([semantic-conventions-genai #443](https://github.com/open-telemetry/semantic-conventions-genai/pull/443), [#607](https://github.com/open-telemetry/semantic-conventions-genai/pull/607)). Several tools already compute an **estimate** before a call (provider token-counting APIs, budget gates, cost-based routers), but none records it in telemetry, so nobody can see how good those estimates are. CostQuote produces the estimate as a range and writes it on the same trace as the bill.

> Status: v0.3.0. Tested on about 1,000 live calls across two Anthropic models: 80% cost intervals covered 81–86% of held-out calls. See [docs/RESULTS.md](docs/RESULTS.md).

## Results at a glance

| Test calls, Experiment 2 | Haiku 5.5 | Sonnet 5.5 |
| --- | --- | --- |
| Interval coverage (nominal 81%) | 86% | 81% |
| CostQuote median error | 13.3% | 11.8% |
| Global-average baseline, median error | 243% | 136% |

The same prompt sometimes reasons and sometimes does not, so cost must be forecast as a range. Full method, findings and limitations: [docs/RESULTS.md](docs/RESULTS.md). What existing tools already predict: [docs/PRIOR-ART.md](docs/PRIOR-ART.md).

![Interval coverage per prompt and reasoning level](docs/figures/coverage.png)

## How a quote is made

1. Count input tokens before the call (provider token-counting API, free; Anthropic documents it as a close estimate).
2. Find comparable past calls: same provider, model, prompt template and effort level. Fall back to the same model, then to a bound.
3. Reshape each past call to the new input size, keeping its cache shares and its output and reasoning tokens.
4. Price each reshaped call with a price card, using disjoint cost classes.
5. Report the median cost and an 80% prediction interval built from ranked past calls (distribution-free; honest even with few samples), plus the share of past calls that used reasoning.
6. After the call, compare the actual cost with the quote and add the call to history.

## Example

```python
from costquote import ProfileKey, ProfileStore, QuoteRequest, Rates, UsageRecord, make_quote, quote_attributes

rates = Rates(input=0.10, output=0.50, cache_read=0.01, cache_write=0.125, version="2026-12-15")
key = ProfileKey("anthropic", "claude-haiku-5-5", "ticket-triage")

store = ProfileStore()
for out in [100, 120, 140, 160, 500]:          # past calls for this template
    store.add(key, UsageRecord(input_tokens=400, output_tokens=out))

quote = make_quote(QuoteRequest(key, input_tokens=1000, max_output_tokens=2000), store, rates)
print(quote.cost)                 # Range(low=..., p50=..., high=...)
print(quote_attributes(quote))    # span attributes under costquote.*
```

## What it writes on the span

Attributes use the placeholder namespace `costquote.*` until the OpenTelemetry GenAI SIG agrees on names. CostQuote never writes `gen_ai.*` attributes.

| Attribute | Meaning |
| --- | --- |
| `costquote.cost.low`, `.p50`, `.high` | Predicted cost: median and prediction interval |
| `costquote.cost.interval_coverage` | Nominal coverage of the interval for the samples available |
| `costquote.cost.currency` | ISO 4217 currency code |
| `costquote.input_tokens` | Input tokens counted before the call |
| `costquote.output_tokens.p50`, `.high` | Predicted output tokens, including reasoning |
| `costquote.reasoning_tokens.p50` | Predicted reasoning tokens |
| `costquote.reasoning.probability` | Share of comparable past calls that used reasoning |
| `costquote.basis` | `learned`, `model_fallback` or `bound` |
| `costquote.samples` | Past calls behind the quote |
| `costquote.price_version` | Price card version |
| `costquote.estimator` | Estimator name and version |

## Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
```

## Related

- [otel-genai-cost-probe](https://github.com/jyostnaseelam-jpg/otel-genai-cost-probe): tests the OpenTelemetry cost conventions against live provider responses.

## License

Apache-2.0
