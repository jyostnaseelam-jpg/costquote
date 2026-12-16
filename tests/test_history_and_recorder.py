"""Tests for learning from spans and for the round trip quote -> span -> history."""

import json

import pytest

from costquote import ProfileKey, ProfileStore, QuoteRequest, Rates, UsageRecord, make_quote
from costquote.history import (
    build_store, key_from_attributes, load_store, read_span_attributes, save_store, usage_from_attributes,
)
from costquote.recorder import span_attributes

HAIKU = Rates(input=0.10, output=0.50, cache_read=0.01, cache_write=0.125, version="2026-12-15")

SPAN = {
    "gen_ai.provider.name": "anthropic",
    "gen_ai.request.model": "claude-haiku-5-5",
    "gen_ai.prompt.name": "ticket-triage",
    "gen_ai.prompt.version": "2",
    "gen_ai.request.reasoning.level": "high",
    "gen_ai.usage.input_tokens": 15018,
    "gen_ai.usage.output_tokens": 100,
    "gen_ai.usage.cache_write.input_tokens": 15002,
    "gen_ai.usage.reasoning.output_tokens": 59,
}


def test_key_uses_standard_prompt_and_reasoning_attributes():
    assert key_from_attributes(SPAN) == ProfileKey("anthropic", "claude-haiku-5-5", "ticket-triage@2", "high")


def test_key_defaults_when_prompt_and_effort_missing():
    k = key_from_attributes({"gen_ai.provider.name": "anthropic", "gen_ai.response.model": "m"})
    assert (k.model, k.template_id, k.effort) == ("m", "unknown", "default")


def test_usage_reads_new_and_legacy_cache_write_names():
    assert usage_from_attributes(SPAN).cache_write_tokens == 15002
    legacy = {**SPAN}
    del legacy["gen_ai.usage.cache_write.input_tokens"]
    legacy["gen_ai.usage.cache_creation.input_tokens"] = 7
    assert usage_from_attributes(legacy).cache_write_tokens == 7


def test_build_store_skips_spans_without_usage_or_key(tmp_path):
    p = tmp_path / "spans.jsonl"
    lines = [{"attributes": SPAN}, SPAN, {"attributes": {"gen_ai.provider.name": "x"}}, {"name": "no attrs"}]
    p.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    store, skipped = build_store(read_span_attributes(p))
    assert skipped == 2
    assert sum(len(v) for v in store.records.values()) == 2


def test_store_round_trips_through_json(tmp_path):
    store = ProfileStore(min_samples=3)
    store.add(ProfileKey("a", "m", "t"), UsageRecord(10, 5, 1, 2, 3))
    save_store(store, tmp_path / "s.json")
    loaded = load_store(tmp_path / "s.json")
    assert loaded.min_samples == 3 and loaded.records == store.records


def test_span_written_by_recorder_is_learnable_again():
    key = ProfileKey("anthropic", "claude-haiku-5-5", "triage@1", "high")
    q = make_quote(QuoteRequest(key, input_tokens=500, max_output_tokens=1000), ProfileStore(), HAIKU)
    actual = UsageRecord(input_tokens=500, output_tokens=120, reasoning_tokens=40)
    attrs = span_attributes(q, actual, HAIKU)
    assert attrs["costquote.actual_cost"] == pytest.approx((500 * 0.10 + 120 * 0.50) / 1e6)
    assert attrs["costquote.in_range"] is True
    store, skipped = build_store([attrs])
    assert skipped == 0
    assert store.records[key] == [actual]
