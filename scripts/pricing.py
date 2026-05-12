"""Token-to-USD pricing lookup. Loads pricing.json once and resolves model IDs by longest-prefix match."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass
class ModelPrices:
    input: float
    output: float
    cache_write: float
    cache_read: float


@lru_cache(maxsize=1)
def _load_table(path: str | None = None) -> dict:
    p = Path(path) if path else Path(__file__).parent / "pricing.json"
    return json.loads(p.read_text(encoding="utf-8"))


def prices_for(model_id: str, pricing_path: str | None = None) -> ModelPrices:
    table = _load_table(pricing_path)
    models = table.get("models", {})
    best_key = ""
    for k in models:
        if model_id.startswith(k) and len(k) > len(best_key):
            best_key = k
    src = models.get(best_key) or table.get("fallback") or {}
    return ModelPrices(
        input=float(src.get("input", 0.0)),
        output=float(src.get("output", 0.0)),
        cache_write=float(src.get("cache_write", 0.0)),
        cache_read=float(src.get("cache_read", 0.0)),
    )


def cost_for_usage(
    *,
    model: str,
    input_tokens: int,
    output_tokens: int,
    cache_creation_input_tokens: int,
    cache_read_input_tokens: int,
    pricing_path: str | None = None,
) -> float:
    p = prices_for(model, pricing_path)
    per_token = 1_000_000.0
    return (
        input_tokens * p.input
        + output_tokens * p.output
        + cache_creation_input_tokens * p.cache_write
        + cache_read_input_tokens * p.cache_read
    ) / per_token
