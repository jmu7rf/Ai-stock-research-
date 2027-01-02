"""Price tiers. Bands do not overlap."""

from __future__ import annotations

from typing import Any

TIERS: list[dict[str, Any]] = [
    {
        "id": "under5",
        "label": "Under $5",
        "price_min": 0.0,
        "price_max": 5.0,
        "max_inclusive": False,
        "dollar_volume_min": 50_000,
        "legacy_paths": True,
    },
    {
        "id": "mid",
        "label": "$5-$50",
        "price_min": 5.0,
        "price_max": 50.0,
        "max_inclusive": False,
        "dollar_volume_min": 1_000_000,
        "legacy_paths": False,
    },
    {
        "id": "high",
        "label": "$50-$100",
        "price_min": 50.0,
        "price_max": 100.0,
        "max_inclusive": True,
        "dollar_volume_min": 5_000_000,
        "legacy_paths": False,
    },
]


def tier_by_id(tier_id: str) -> dict[str, Any]:
    for tier in TIERS:
        if tier["id"] == tier_id:
            return tier
    raise KeyError(tier_id)


def price_in_tier(price: float, tier: dict[str, Any]) -> bool:
    if price < tier["price_min"]:
        return False
    if tier.get("max_inclusive"):
        return price <= tier["price_max"]
    return price < tier["price_max"]
