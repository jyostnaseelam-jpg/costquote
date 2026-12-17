# Prior art: predicting LLM cost before a call

Tools already compute a cost before a request is sent, but none of them records that prediction in OpenTelemetry. Each row below was checked in the released package source on December 17, 2026. Paths are relative to the installed package.

| Tool and version | What it predicts before the call | Where in the source | Used for | Recorded in telemetry? |
| --- | --- | --- | --- | --- |
| Anthropic Python SDK 2.22.0 | Input tokens | `anthropic/resources/messages/messages.py`, `Messages.count_tokens` | Any caller | No |
| OpenAI Python SDK 3.72.0 | Input tokens | `openai/resources/responses/input_tokens.py`, `InputTokens.count` | Any caller | No |
| Google Gen AI SDK 3.11.1 | Input tokens | `google/genai/models.py`, `Models.count_tokens` and `compute_tokens` | Any caller | No |
| Pydantic AI 2.82.0 | Input tokens and their price, described in the source as a lower bound | `pydantic_ai/_agent_graph.py`, `_check_counted_tokens`, with `UsageLimits(count_tokens_before_request=True, cost_limit=...)` | Budget gate: the run's cost plus the counted price is checked against `cost_limit` before sending | No. The price is added to a copy of the run's usage, and the `operation.cost` histogram in `models/instrumented.py` records only response cost |
| LiteLLM 1.114.0 | Cost per candidate deployment | `litellm/proxy/common_utils/cache_aware_routing.py`, `CacheAwareChoice.estimated_cost` | Cost-aware routing | No |
| LiteLLM 1.114.0 | Input cost of a billed failed attempt | `litellm/proxy/utils.py`, `_estimated_input_cost` | Spend tracking | Stored in `response_cost`, the same field as billed cost |

## What this shows

1. **Input is predicted widely, output nowhere.** Every tool that prices a request before sending it prices input only, because output tokens do not exist yet. Pydantic AI's source says so directly.
2. **Predictions drive decisions** (blocking a run, choosing a deployment), but the predicted value is not kept, so it cannot be compared with what was billed.
3. **One prediction already lands in an actual-cost field.** LiteLLM stores an estimated input cost in `response_cost`, where a reader cannot tell it from a billed amount.

## Telemetry behaviour of a blocked call

First reported on [issue #865](https://github.com/open-telemetry/semantic-conventions-genai/issues/865) and reproduced with [`examples/pydantic_ai_blocked_call.py`](../examples/pydantic_ai_blocked_call.py) (Pydantic AI 2.82.0, OpenTelemetry SDK 1.46.1, a stub model priced as `gpt-4o` that counts 1,000,000 input tokens, so a predicted input cost of $2.50). Output: [`results/prior-art/pydantic-ai-2.82.0-blocked-call.json`](../results/prior-art/pydantic-ai-2.82.0-blocked-call.json).

| Chat span | Blocked (`cost_limit` $0.01) | Control (`cost_limit` $100) |
| --- | --- | --- |
| Request sent | No | Yes |
| Status | ERROR | UNSET |
| `error.type` | Not set | Not set |
| `gen_ai.request.model`, `gen_ai.provider.name`, `gen_ai.usage.*` | Not set | Set |
| Where the limit appears | `exception` event of type `pydantic_ai.exceptions.UsageLimitExceeded` | – |
| Where the $2.50 prediction appears | Only inside the free-text exception message | – |

So the prediction behind a blocked call is not queryable today. An attribute on the inference span would make it so, at least in this library.

## How to re-check

```bash
pip install "pydantic-ai-slim==2.82.0" opentelemetry-sdk && python examples/pydantic_ai_blocked_call.py

pip download --no-deps pydantic-ai-slim==2.82.0 litellm==1.114.0 openai==3.72.0 google-genai==3.11.1 anthropic==2.22.0 -d wheels
cd wheels && for w in *.whl; do unzip -q -o "$w" -d src; done
grep -n "lower bound" src/pydantic_ai/_agent_graph.py
grep -n "estimated_cost" src/litellm/proxy/common_utils/cache_aware_routing.py
grep -n "response_cost=_estimated_input_cost" src/litellm/proxy/utils.py
```
