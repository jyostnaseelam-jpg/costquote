"""Anthropic adapter: count input tokens before a call, and turn a response's usage into a UsageRecord.

Token counting (POST /v1/messages/count_tokens) is free but rate limited, and Anthropic documents the
count as an estimate that may differ from billed input by a small amount. calibrate() measures that.
"""

from __future__ import annotations

from .model import ProfileKey, ProfileStore, Quote, QuoteRequest, Rates, UsageRecord, make_quote

PROVIDER = "anthropic"

# Request fields that messages.count_tokens accepts (Python SDK 2.21.0). max_tokens is not one of them.
COUNT_FIELDS = frozenset({
    "messages", "system", "tools", "tool_choice", "thinking", "output_config", "speed", "cache_control",
})


def count_input_tokens(client, model: str, **request) -> int:
    """Count input tokens for the request you are about to send. Extra fields are ignored."""
    params = {k: v for k, v in request.items() if k in COUNT_FIELDS}
    return client.messages.count_tokens(model=model, **params).input_tokens


def quote(client, store: ProfileStore, rates: Rates, template_id: str, model: str,
          effort: str = "default", **request) -> Quote:
    """Count the request's input, then quote it. request must include max_tokens."""
    if "max_tokens" not in request:
        raise ValueError("request needs max_tokens: it bounds the worst-case output cost")
    key = ProfileKey(PROVIDER, model, template_id, effort)
    n = count_input_tokens(client, model, **request)
    return make_quote(QuoteRequest(key, n, request["max_tokens"]), store, rates)


def _get(obj, name):
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def usage_record(usage) -> UsageRecord:
    """Map an Anthropic usage object (or dict) to spec totals.

    gen_ai.usage.input_tokens = input_tokens + cache_read_input_tokens + cache_creation_input_tokens
    gen_ai.usage.reasoning.output_tokens = output_tokens_details.thinking_tokens (approximate, per Anthropic)
    """
    base = _get(usage, "input_tokens") or 0
    read = _get(usage, "cache_read_input_tokens") or 0
    write = _get(usage, "cache_creation_input_tokens") or 0
    details = _get(usage, "output_tokens_details")
    thinking = (_get(details, "thinking_tokens") or 0) if details is not None else 0
    return UsageRecord(
        input_tokens=base + read + write,
        output_tokens=_get(usage, "output_tokens") or 0,
        cache_read_tokens=read,
        cache_write_tokens=write,
        reasoning_tokens=thinking,
    )


def call_with_quote(client, store: ProfileStore, rates: Rates, template_id: str, model: str,
                    effort: str = "default", **request):
    """Quote, make the real call, then learn from it.

    Returns (response, span_attributes). The call's usage is added to the store, so the next quote for
    the same template learns from it. Pass effort as the reasoning level you send (e.g. via output_config).
    """
    from .recorder import span_attributes

    q = quote(client, store, rates, template_id, model, effort, **request)
    response = client.messages.create(model=model, **request)
    actual = usage_record(response.usage)
    attrs = span_attributes(q, actual, rates)
    store.add(q.key, actual)
    return response, attrs
