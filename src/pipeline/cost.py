"""Per-model token pricing — USD per 1,000,000 tokens. Confirm current rates."""

RATES = {
    "gpt-4o-mini": {"in": 0.15, "out": 0.60},
    "gpt-4o":      {"in": 2.50, "out": 10.00},
}


def cost_from_usage(model: str, usage) -> float:
    """Dollar cost of one call, from the API's reported token usage."""
    rate = RATES.get(model, RATES["gpt-4o-mini"])
    cost = (usage.prompt_tokens * rate["in"] + usage.completion_tokens * rate["out"]) / 1_000_000
    return round(cost, 8)