# CostQuote

Forecast the cost of an LLM call before it runs, and record it next to the actual cost in OpenTelemetry traces.

OpenTelemetry is standardizing how the **actual** cost of an LLM call is recorded ([semantic-conventions-genai #443](https://github.com/open-telemetry/semantic-conventions-genai/pull/443), [#607](https://github.com/open-telemetry/semantic-conventions-genai/pull/607)). Several tools already compute an **estimate** before a call (provider token-counting APIs, budget gates, cost-based routers), but none records it in telemetry, so nobody can see how good those estimates are. CostQuote produces the estimate as a range and writes it on the same trace as the bill.

> Status: early (v0.1.0). Quote math, Anthropic token counting, learning from saved traces (standard `gen_ai.*` attributes, including `gen_ai.prompt.name` and `gen_ai.request.reasoning.level`) and a quote-call-learn loop are done and tested. A live accuracy experiment is next.

## How a quote is made

1. Count input tokens before the call (provider token-counting API, free; Anthropic documents it as a close estimate).
2. Find comparable past calls: same provider, model, prompt template and effort level. Fall back to the same model, then to a bound.
3. Reshape each past call to the new input size, keeping its cache shares and its output and reasoning tokens.
4. Price each reshaped call with a price card, using disjoint cost classes.
5. Report the 10th, 50th and 90th percentile cost.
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
print(quote.cost)                 # Range(p10=..., p50=..., p90=...)
print(quote_attributes(quote))    # span attributes under costquote.*
```

## What it writes on the span

Attributes use the placeholder namespace `costquote.*` until the OpenTelemetry GenAI SIG agrees on names. CostQuote never writes `gen_ai.*` attributes.

| Attribute | Meaning |
| --- | --- |
| `costquote.cost.p10`, `.p50`, `.p90` | Predicted cost range |
| `costquote.cost.currency` | ISO 4217 currency code |
| `costquote.input_tokens` | Input tokens counted before the call |
| `costquote.output_tokens.p50`, `.p90` | Predicted output tokens, including reasoning |
| `costquote.reasoning_tokens.p50` | Predicted reasoning tokens |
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
