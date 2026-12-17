"""What telemetry does Pydantic AI emit when a cost limit blocks a request?

Runs the same one-turn agent twice with a stub model that is priced like gpt-4o and
counts 1,000,000 input tokens (a predicted input cost of $2.50):

  blocked: cost_limit $0.01, so the request is never sent
  control: cost_limit $100, so the request is sent

and prints every span attribute, the span status and any exception event for both.
No network calls and no API key are needed.

Usage:
    pip install "pydantic-ai-slim==2.82.0" opentelemetry-sdk
    python examples/pydantic_ai_blocked_call.py
"""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal
from importlib.metadata import version

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic_ai import Agent
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.models.instrumented import InstrumentationSettings
from pydantic_ai.models.test import TestModel
from pydantic_ai.usage import RequestUsage, UsageLimits

COUNTED_INPUT_TOKENS = 1_000_000  # $2.50 at gpt-4o's input price in genai-prices


class PricedStub(TestModel):
    """TestModel that reports a priceable model name and implements token counting."""

    requests_sent = 0

    @property
    def model_name(self) -> str:
        return "gpt-4o"

    @property
    def system(self) -> str:
        return "openai"

    async def count_tokens(self, messages, model_settings, model_request_parameters) -> RequestUsage:
        return RequestUsage(input_tokens=COUNTED_INPUT_TOKENS)

    async def request(self, *args, **kwargs):
        PricedStub.requests_sent += 1
        return await super().request(*args, **kwargs)


def run(label: str, cost_limit: str) -> dict:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    Agent.instrument_all(InstrumentationSettings(tracer_provider=provider))
    PricedStub.requests_sent = 0
    limits = UsageLimits(count_tokens_before_request=True, cost_limit=Decimal(cost_limit))
    outcome = "completed"
    try:
        asyncio.run(Agent(PricedStub()).run("hi", usage_limits=limits))
    except UsageLimitExceeded as error:
        outcome = f"UsageLimitExceeded: {error}"
    spans = []
    for span in exporter.get_finished_spans():
        spans.append({
            "name": span.name,
            "status": span.status.status_code.name,
            "attribute_keys": sorted(span.attributes or {}),
            "error.type": (span.attributes or {}).get("error.type"),
            "cost_attributes": {k: v for k, v in (span.attributes or {}).items() if "cost" in k},
            "exception_events": [
                {k: v for k, v in (event.attributes or {}).items() if k != "exception.stacktrace"}
                for event in span.events if event.name == "exception"
            ],
        })
    return {"run": label, "cost_limit": cost_limit, "outcome": outcome,
            "requests_sent": PricedStub.requests_sent, "spans": spans}


def main() -> None:
    print(json.dumps({
        "pydantic_ai": version("pydantic-ai-slim"),
        "opentelemetry_sdk": version("opentelemetry-sdk"),
        "runs": [run("blocked", "0.01"), run("control", "100")],
    }, indent=2, default=str))


if __name__ == "__main__":
    main()
