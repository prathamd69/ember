"""DB row -> public API model. Only allowlisted fields cross this boundary.

Private fields (contact, change_kind, change_id, internal flags) are dropped.
"""

from typing import Any

from core.models import NeedRow, StockRow

STOCK_FIELDS = (
    "point_id",
    "item_type",
    "region_id",
    "available",
    "reserved",
    "delivered",
    "donated",
    "updated_at",
)
NEED_FIELDS = (
    "shelter_id",
    "item_type",
    "region_id",
    "need_remaining",
    "in_transit",
    "delivered",
    "urgency",
    "updated_at",
)


def priority(need_remaining: int, urgency: int, cold_index: float) -> float:
    """Board v1 score: need_remaining x urgency x (1 + 2 x cold_index)."""
    return float(need_remaining * urgency * (1 + 2 * cold_index))


def region_cold_index(region: dict[str, Any]) -> float:
    """Neutral (0) when absent or out of range."""
    value = region.get("cold_index", 0)
    if not isinstance(value, int | float) or not 0 <= value <= 1:
        return 0.0
    return float(value)


def stock_public(row: dict[str, Any]) -> StockRow:
    return StockRow(**{field: row[field] for field in STOCK_FIELDS})


def need_public(row: dict[str, Any], cold_index: float) -> NeedRow:
    data = {field: row[field] for field in NEED_FIELDS}
    data["priority"] = priority(row["need_remaining"], row["urgency"], cold_index)
    return NeedRow(**data)
