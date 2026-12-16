"""CostQuote data model and quote math.

A quote is a cost forecast made before an LLM call runs. It has three parts:
  - input tokens: counted before the call by the provider's token-counting API (a close estimate)
  - output and reasoning tokens: a range learned from past calls with the same profile key
  - cost: a range, computed by pricing each past call's usage shape at the current input size

Everything here is pure (no network, no OpenTelemetry SDK) so it can be tested directly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

ESTIMATOR_NAME = "costquote"
ESTIMATOR_VERSION = "0.1.0"
NAMESPACE = "costquote"  # placeholder namespace until the OTel GenAI SIG decides names
PER_MILLION = 1_000_000


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Rates:
    """Prices in currency units per 1 million tokens."""

    input: float
    output: float
    cache_read: float | None = None
    cache_write: float | None = None
    reasoning: float | None = None  # defaults to the output rate
    currency: str = "USD"
    version: str = ""               # price card date or tag, recorded on every quote

    def rate(self, name: str) -> float:
        value = getattr(self, name)
        if value is not None:
            return value
        return self.output if name == "reasoning" else self.input


@dataclass(frozen=True)
class ProfileKey:
    """What makes two calls comparable. template_id names the prompt template, not its text."""

    provider: str
    model: str
    template_id: str
    effort: str = "default"


@dataclass(frozen=True)
class UsageRecord:
    """The usage shape of one past call, in spec terms (gen_ai.usage.*)."""

    input_tokens: int                 # total, including cache reads and writes
    output_tokens: int                # total, including reasoning
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    reasoning_tokens: int = 0

    @property
    def cache_read_share(self) -> float:
        return self.cache_read_tokens / self.input_tokens if self.input_tokens else 0.0

    @property
    def cache_write_share(self) -> float:
        return self.cache_write_tokens / self.input_tokens if self.input_tokens else 0.0


@dataclass(frozen=True)
class QuoteRequest:
    key: ProfileKey
    input_tokens: int                 # counted input for this request
    max_output_tokens: int            # the request's output cap; bounds the worst case


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Range:
    low: float     # lower end of the prediction interval
    p50: float     # median
    high: float    # upper end of the prediction interval


@dataclass(frozen=True)
class Quote:
    key: ProfileKey
    input_tokens: int
    output_tokens: Range
    reasoning_tokens: Range
    cost: Range
    currency: str
    basis: str                        # "learned", "model_fallback" or "bound"
    samples: int
    price_version: str
    reasoning_probability: float = 0.0  # share of comparable past calls that used reasoning tokens
    interval_coverage: float = 0.0      # nominal coverage of [cost.low, cost.high]
    estimator: str = f"{ESTIMATOR_NAME}/{ESTIMATOR_VERSION}"


# ---------------------------------------------------------------------------
# Math
# ---------------------------------------------------------------------------


def quantile(values: list[float], q: float) -> float:
    """Linear-interpolation quantile (same as numpy's default). q in [0, 1]."""
    if not values:
        raise ValueError("quantile of empty list")
    xs = sorted(values)
    pos = (len(xs) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def to_range(values: list[float], coverage: float = 0.8) -> Range:
    """Median plus a distribution-free prediction interval for the next value.

    For n past values sorted x1..xn, [x_k, x_(n+1-k)] contains a new value with probability
    (n + 1 - 2k) / (n + 1) when calls are exchangeable. k is the largest value that still reaches
    the target coverage; with too few samples the interval is [min, max] and covers less.
    Plain percentiles of a small sample are too narrow, which is why this is used instead.
    """
    xs = sorted(values)
    n = len(xs)
    k = math.floor((n + 1) * (1 - coverage) / 2)
    if k < 1:
        low, high = xs[0], xs[-1]
    else:
        low, high = xs[k - 1], xs[n - k]
    return Range(low, quantile(xs, 0.50), high)


def interval_coverage(n: int, coverage: float = 0.8) -> float:
    """Nominal coverage actually achieved by to_range for n samples."""
    k = max(1, math.floor((n + 1) * (1 - coverage) / 2)) if n >= 1 else 0
    return (n + 1 - 2 * k) / (n + 1) if n else 0.0


def price_usage(u: UsageRecord, r: Rates) -> float:
    """Cost of one call, with disjoint classes as in PR #607."""
    plain_in = u.input_tokens - u.cache_read_tokens - u.cache_write_tokens
    plain_out = u.output_tokens - u.reasoning_tokens
    total = (plain_in * r.rate("input")
             + u.cache_read_tokens * r.rate("cache_read")
             + u.cache_write_tokens * r.rate("cache_write")
             + plain_out * r.output
             + u.reasoning_tokens * r.rate("reasoning"))
    return total / PER_MILLION


def rescale(u: UsageRecord, input_tokens: int) -> UsageRecord:
    """The same call shape at a different input size: keep cache shares and output as observed."""
    cr = round(input_tokens * u.cache_read_share)
    cw = min(round(input_tokens * u.cache_write_share), input_tokens - cr)
    return UsageRecord(input_tokens, u.output_tokens, cr, cw, u.reasoning_tokens)


@dataclass
class ProfileStore:
    """Past usage grouped by profile key. min_samples: below this, fall back."""

    min_samples: int = 5
    records: dict[ProfileKey, list[UsageRecord]] = field(default_factory=dict)

    def add(self, key: ProfileKey, record: UsageRecord) -> None:
        self.records.setdefault(key, []).append(record)

    def lookup(self, key: ProfileKey) -> tuple[list[UsageRecord], str]:
        exact = self.records.get(key, [])
        if len(exact) >= self.min_samples:
            return exact, "learned"
        same_model = [u for k, us in self.records.items()
                      if (k.provider, k.model, k.effort) == (key.provider, key.model, key.effort) for u in us]
        if len(same_model) >= self.min_samples:
            return same_model, "model_fallback"
        return [], "bound"


def make_quote(req: QuoteRequest, store: ProfileStore, rates: Rates) -> Quote:
    history, basis = store.lookup(req.key)
    if basis == "bound":
        # No history: cheapest is no output; worst case is the output cap, all billed at the output rate.
        low = price_usage(UsageRecord(req.input_tokens, 0), rates)
        high = price_usage(UsageRecord(req.input_tokens, req.max_output_tokens), rates)
        zero = Range(0, 0, 0)
        cap = Range(0, req.max_output_tokens / 2, req.max_output_tokens)
        return Quote(req.key, req.input_tokens, cap, zero, Range(low, (low + high) / 2, high),
                     rates.currency, basis, 0, rates.version, 0.0, 1.0)
    shaped = [rescale(u, req.input_tokens) for u in history]
    return Quote(
        key=req.key,
        input_tokens=req.input_tokens,
        output_tokens=to_range([u.output_tokens for u in shaped]),
        reasoning_tokens=to_range([u.reasoning_tokens for u in shaped]),
        cost=to_range([price_usage(u, rates) for u in shaped]),
        currency=rates.currency,
        basis=basis,
        samples=len(history),
        price_version=rates.version,
        reasoning_probability=sum(u.reasoning_tokens > 0 for u in history) / len(history),
        interval_coverage=round(interval_coverage(len(history)), 3),
    )


# ---------------------------------------------------------------------------
# Telemetry and calibration
# ---------------------------------------------------------------------------


def quote_attributes(q: Quote) -> dict:
    """Span attributes for a quote, in the placeholder namespace. Never writes gen_ai.* keys."""
    n = NAMESPACE
    return {
        f"{n}.cost.low": q.cost.low,
        f"{n}.cost.p50": q.cost.p50,
        f"{n}.cost.high": q.cost.high,
        f"{n}.cost.interval_coverage": q.interval_coverage,
        f"{n}.cost.currency": q.currency,
        f"{n}.input_tokens": q.input_tokens,  # counted, not billed
        f"{n}.output_tokens.p50": q.output_tokens.p50,
        f"{n}.output_tokens.high": q.output_tokens.high,
        f"{n}.reasoning_tokens.p50": q.reasoning_tokens.p50,
        f"{n}.reasoning.probability": q.reasoning_probability,
        f"{n}.basis": q.basis,
        f"{n}.samples": q.samples,
        f"{n}.price_version": q.price_version,
        f"{n}.estimator": q.estimator,
    }


@dataclass(frozen=True)
class Calibration:
    actual_cost: float
    error_ratio: float      # (actual - p50) / actual; positive means the quote was too low
    in_range: bool          # actual within [cost.low, cost.high]


def calibrate(q: Quote, actual: UsageRecord, rates: Rates) -> Calibration:
    cost = price_usage(actual, rates)
    err = (cost - q.cost.p50) / cost if cost else 0.0
    return Calibration(cost, err, q.cost.low <= cost <= q.cost.high)
