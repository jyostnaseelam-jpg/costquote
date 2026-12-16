"""Learn history from saved spans, and save or load a ProfileStore.

Reads only standard OpenTelemetry GenAI attributes, so it works with traces from any instrumentation:
  provider   gen_ai.provider.name
  model      gen_ai.request.model (falls back to gen_ai.response.model)
  template   gen_ai.prompt.name, plus gen_ai.prompt.version when present
  effort     gen_ai.request.reasoning.level
  usage      gen_ai.usage.input_tokens, .output_tokens, .cache_read.input_tokens,
             .cache_write.input_tokens, .reasoning.output_tokens
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Iterator

from .model import ProfileKey, ProfileStore, UsageRecord

UNKNOWN_TEMPLATE = "unknown"


def key_from_attributes(a: dict) -> ProfileKey | None:
    provider = a.get("gen_ai.provider.name")
    model = a.get("gen_ai.request.model") or a.get("gen_ai.response.model")
    if not provider or not model:
        return None
    name = a.get("gen_ai.prompt.name") or UNKNOWN_TEMPLATE
    version = a.get("gen_ai.prompt.version")
    template = f"{name}@{version}" if version else name
    effort = a.get("gen_ai.request.reasoning.level") or "default"
    return ProfileKey(str(provider), str(model), str(template), str(effort))


def usage_from_attributes(a: dict) -> UsageRecord | None:
    inp, out = a.get("gen_ai.usage.input_tokens"), a.get("gen_ai.usage.output_tokens")
    if inp is None or out is None:
        return None
    write = a.get("gen_ai.usage.cache_write.input_tokens")
    if write is None:  # name used before the cache_write rename
        write = a.get("gen_ai.usage.cache_creation.input_tokens")
    return UsageRecord(
        input_tokens=int(inp),
        output_tokens=int(out),
        cache_read_tokens=int(a.get("gen_ai.usage.cache_read.input_tokens") or 0),
        cache_write_tokens=int(write or 0),
        reasoning_tokens=int(a.get("gen_ai.usage.reasoning.output_tokens") or 0),
    )


def read_span_attributes(path: Path) -> Iterator[dict]:
    """JSON lines, each either {"attributes": {...}} or a flat attribute dict."""
    with Path(path).open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            yield obj.get("attributes", obj) if isinstance(obj, dict) else {}


def build_store(spans: Iterable[dict], min_samples: int = 5) -> tuple[ProfileStore, int]:
    """Returns the store and the number of spans skipped (no key or no usage)."""
    store, skipped = ProfileStore(min_samples=min_samples), 0
    for a in spans:
        key, usage = key_from_attributes(a), usage_from_attributes(a)
        if key is None or usage is None:
            skipped += 1
            continue
        store.add(key, usage)
    return store, skipped


def save_store(store: ProfileStore, path: Path) -> None:
    data = {
        "min_samples": store.min_samples,
        "profiles": [
            {"key": vars(k), "records": [vars(u) for u in us]}
            for k, us in store.records.items()
        ],
    }
    Path(path).write_text(json.dumps(data, indent=1))


def load_store(path: Path) -> ProfileStore:
    data = json.loads(Path(path).read_text())
    store = ProfileStore(min_samples=data.get("min_samples", 5))
    for p in data["profiles"]:
        key = ProfileKey(**p["key"])
        for r in p["records"]:
            store.add(key, UsageRecord(**r))
    return store
