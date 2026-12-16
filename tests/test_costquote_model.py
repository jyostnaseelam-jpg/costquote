"""Tests for the CostQuote data model. Rates use claude-haiku-5-5 list prices (USD per 1M tokens, Dec 2026)."""

import pytest

from costquote import (
    ProfileKey, ProfileStore, QuoteRequest, Rates, UsageRecord,
    calibrate, make_quote, price_usage, quantile, quote_attributes,
)

HAIKU = Rates(input=0.10, output=0.50, cache_read=0.01, cache_write=0.125, version="2026-12-15")
KEY = ProfileKey("anthropic", "claude-haiku-5-5", "ticket-triage")


def test_quantile_matches_linear_interpolation():
    assert quantile([10, 20, 30, 40, 50], 0.5) == 30
    assert quantile([10, 20, 30, 40, 50], 0.1) == pytest.approx(14)
    assert quantile([10, 20, 30, 40, 50], 0.9) == pytest.approx(46)


def test_price_matches_live_probe_cache_write_row():
    # Live run, Dec 15: 15,018 input (15,002 cache write), 100 output of which 59 thinking -> $0.001927
    u = UsageRecord(input_tokens=15018, output_tokens=100, cache_write_tokens=15002, reasoning_tokens=59)
    assert price_usage(u, HAIKU) == pytest.approx(0.00192685)


def test_no_history_gives_bound_from_output_cap():
    q = make_quote(QuoteRequest(KEY, input_tokens=1000, max_output_tokens=2000), ProfileStore(), HAIKU)
    assert q.basis == "bound" and q.samples == 0
    assert q.cost.low == pytest.approx(1000 * 0.10 / 1e6)
    assert q.cost.high == pytest.approx((1000 * 0.10 + 2000 * 0.50) / 1e6)


def test_learned_quote_uses_history_at_current_input_size():
    store = ProfileStore(min_samples=5)
    for out in [100, 120, 140, 160, 500]:
        store.add(KEY, UsageRecord(input_tokens=400, output_tokens=out))
    q = make_quote(QuoteRequest(KEY, input_tokens=1000, max_output_tokens=2000), store, HAIKU)
    assert q.basis == "learned" and q.samples == 5
    assert q.output_tokens.p50 == 140
    assert q.cost.p50 == pytest.approx((1000 * 0.10 + 140 * 0.50) / 1e6)
    assert q.cost.low <= q.cost.p50 <= q.cost.high


def test_cache_shares_carry_over_to_new_input_size():
    store = ProfileStore(min_samples=1)
    store.add(KEY, UsageRecord(input_tokens=1000, output_tokens=10, cache_read_tokens=900))
    q = make_quote(QuoteRequest(KEY, input_tokens=2000, max_output_tokens=50), store, HAIKU)
    # 2000 input at a 90% cache-read share: 200 plain + 1800 cache read
    assert q.cost.p50 == pytest.approx((200 * 0.10 + 1800 * 0.01 + 10 * 0.50) / 1e6)


def test_falls_back_to_same_model_when_template_is_new():
    store = ProfileStore(min_samples=3)
    other = ProfileKey("anthropic", "claude-haiku-5-5", "summary")
    for out in [50, 60, 70]:
        store.add(other, UsageRecord(input_tokens=100, output_tokens=out))
    q = make_quote(QuoteRequest(KEY, input_tokens=100, max_output_tokens=500), store, HAIKU)
    assert q.basis == "model_fallback" and q.samples == 3


def test_attributes_use_own_namespace_only():
    q = make_quote(QuoteRequest(KEY, input_tokens=10, max_output_tokens=10), ProfileStore(), HAIKU)
    attrs = quote_attributes(q)
    assert all(k.startswith("costquote.") for k in attrs)
    assert attrs["costquote.cost.currency"] == "USD"
    assert attrs["costquote.price_version"] == "2026-12-15"
    assert all(isinstance(v, (int, float, str)) for v in attrs.values())


def test_calibration_reports_error_and_range():
    store = ProfileStore(min_samples=5)
    for out in [100, 100, 100, 100, 100]:
        store.add(KEY, UsageRecord(input_tokens=1000, output_tokens=out))
    q = make_quote(QuoteRequest(KEY, input_tokens=1000, max_output_tokens=2000), store, HAIKU)
    c = calibrate(q, UsageRecord(input_tokens=1000, output_tokens=300), HAIKU)
    assert c.error_ratio > 0          # quote too low
    assert not c.in_range              # actual above p90
    assert c.actual_cost == pytest.approx((1000 * 0.10 + 300 * 0.50) / 1e6)


def test_interval_uses_ranked_samples_for_honest_coverage():
    from costquote.model import interval_coverage, to_range
    r = to_range(list(range(1, 11)))           # 10 samples: [min, max] gives 9/11 coverage
    assert (r.low, r.high) == (1, 10)
    assert interval_coverage(10) == pytest.approx(9 / 11)
    r = to_range(list(range(1, 21)))           # 20 samples: k = 2 -> [x2, x19], 17/21 coverage
    assert (r.low, r.high) == (2, 19)
    assert interval_coverage(20) == pytest.approx(17 / 21)


def test_reasoning_probability_is_share_of_history_that_reasoned():
    store = ProfileStore(min_samples=5)
    for th in [0, 0, 0, 200, 300]:
        store.add(KEY, UsageRecord(input_tokens=100, output_tokens=50 + th, reasoning_tokens=th))
    q = make_quote(QuoteRequest(KEY, input_tokens=100, max_output_tokens=1000), store, HAIKU)
    assert q.reasoning_probability == pytest.approx(0.4)
    assert quote_attributes(q)["costquote.reasoning.probability"] == pytest.approx(0.4)
