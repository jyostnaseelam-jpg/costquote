"""Tests for the Anthropic adapter, using a fake client (no network)."""

from types import SimpleNamespace

import pytest

from costquote import ProfileStore, Rates
from costquote import anthropic as cq_anthropic

HAIKU = Rates(input=0.10, output=0.50, cache_read=0.01, cache_write=0.125, version="2026-12-15")


class FakeMessages:
    def __init__(self, tokens):
        self.tokens, self.calls = tokens, []

    def count_tokens(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(input_tokens=self.tokens)


class FakeClient:
    def __init__(self, tokens):
        self.messages = FakeMessages(tokens)


def test_count_passes_only_fields_the_endpoint_accepts():
    client = FakeClient(42)
    n = cq_anthropic.count_input_tokens(
        client, "claude-haiku-5-5", messages=[{"role": "user", "content": "hi"}],
        system="be brief", max_tokens=100, temperature=0.2)
    assert n == 42
    sent = client.messages.calls[0]
    assert sent["model"] == "claude-haiku-5-5"
    assert set(sent) == {"model", "messages", "system"}


def test_quote_counts_then_quotes_with_bound_when_no_history():
    client = FakeClient(1000)
    q = cq_anthropic.quote(client, ProfileStore(), HAIKU, "triage", "claude-haiku-5-5",
                           messages=[{"role": "user", "content": "x"}], max_tokens=2000)
    assert q.input_tokens == 1000 and q.basis == "bound"
    assert q.key.provider == "anthropic" and q.key.template_id == "triage"


def test_quote_requires_max_tokens():
    with pytest.raises(ValueError):
        cq_anthropic.quote(FakeClient(1), ProfileStore(), HAIKU, "t", "m", messages=[])


def test_usage_record_from_live_cache_write_response():
    # Raw usage from the live probe run, Dec 15, 2026 (cache-warm row)
    usage = {"input_tokens": 16, "cache_creation_input_tokens": 15002, "cache_read_input_tokens": 0,
             "output_tokens": 100, "output_tokens_details": {"thinking_tokens": 59}}
    u = cq_anthropic.usage_record(usage)
    assert (u.input_tokens, u.cache_write_tokens, u.output_tokens, u.reasoning_tokens) == (15018, 15002, 100, 59)


def test_usage_record_accepts_sdk_style_objects_without_details():
    usage = SimpleNamespace(input_tokens=36, cache_creation_input_tokens=None,
                            cache_read_input_tokens=None, output_tokens=111, output_tokens_details=None)
    u = cq_anthropic.usage_record(usage)
    assert (u.input_tokens, u.reasoning_tokens) == (36, 0)


class FakeLoopMessages(FakeMessages):
    def create(self, **kwargs):
        usage = {"input_tokens": self.tokens, "output_tokens": 80, "cache_read_input_tokens": 0,
                 "cache_creation_input_tokens": 0, "output_tokens_details": {"thinking_tokens": 30}}
        return SimpleNamespace(usage=usage)


def test_call_with_quote_learns_from_each_call():
    client = FakeClient(200)
    client.messages = FakeLoopMessages(200)
    store = ProfileStore(min_samples=2)
    req = dict(messages=[{"role": "user", "content": "x"}], max_tokens=500)
    _, first = cq_anthropic.call_with_quote(client, store, HAIKU, "triage", "claude-haiku-5-5", **req)
    _, second = cq_anthropic.call_with_quote(client, store, HAIKU, "triage", "claude-haiku-5-5", **req)
    _, third = cq_anthropic.call_with_quote(client, store, HAIKU, "triage", "claude-haiku-5-5", **req)
    assert first["costquote.basis"] == "bound"
    assert third["costquote.basis"] == "learned"
    assert third["costquote.error_ratio"] == pytest.approx(0)   # identical calls: perfect forecast
    assert third["gen_ai.usage.reasoning.output_tokens"] == 30
