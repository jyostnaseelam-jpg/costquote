"""Put a quote and its outcome on one span-attribute dict: quote before, actual usage after.

CostQuote's own attributes use the placeholder namespace costquote.*. Token usage is written with the
current standard gen_ai.usage.* names, as any instrumentation would. Proposed cost attributes from
semantic-conventions-genai PR #443 are not written until they are merged.
"""

from __future__ import annotations

from .model import Quote, Rates, UsageRecord, calibrate, quote_attributes


def request_attributes(q: Quote, prompt_version: str | None = None) -> dict:
    """Standard request attributes describing what was quoted."""
    name, _, version = q.key.template_id.partition("@")
    a = {
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": q.key.provider,
        "gen_ai.request.model": q.key.model,
        "gen_ai.prompt.name": name,
    }
    if version or prompt_version:
        a["gen_ai.prompt.version"] = version or prompt_version
    if q.key.effort != "default":
        a["gen_ai.request.reasoning.level"] = q.key.effort
    return a


def usage_attributes(u: UsageRecord) -> dict:
    return {
        "gen_ai.usage.input_tokens": u.input_tokens,
        "gen_ai.usage.output_tokens": u.output_tokens,
        "gen_ai.usage.cache_read.input_tokens": u.cache_read_tokens,
        "gen_ai.usage.cache_write.input_tokens": u.cache_write_tokens,
        "gen_ai.usage.reasoning.output_tokens": u.reasoning_tokens,
    }


def span_attributes(q: Quote, actual: UsageRecord, rates: Rates) -> dict:
    """Everything one call contributes to a trace: request, quote, actual usage, calibration."""
    c = calibrate(q, actual, rates)
    return {
        **request_attributes(q),
        **quote_attributes(q),
        **usage_attributes(actual),
        "costquote.actual_cost": c.actual_cost,
        "costquote.error_ratio": c.error_ratio,
        "costquote.in_range": c.in_range,
    }
