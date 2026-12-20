"""Strongly consistent lookups for regions and sites, plus reference checks.

These are the "seeded identity" checks: a point ID must be a POINT, a shelter
ID must be a SHELTER, and the item must be configured for the site's region.
"""

from typing import Any

from core import db
from core.config import Settings
from core.errors import NotFound
from core.models import SiteType


def get_region(client: Any, settings: Settings, region_id: str) -> dict[str, Any]:
    response = client.get_item(
        TableName=settings.table("regions"),
        Key={"region_id": db.to_value(region_id)},
        ConsistentRead=True,
    )
    if "Item" not in response:
        raise NotFound("Region not found.", {"region_id": region_id})
    return db.from_item(response["Item"])


def get_site(
    client: Any, settings: Settings, site_id: str, expected_type: SiteType
) -> dict[str, Any]:
    response = client.get_item(
        TableName=settings.table("sites"),
        Key={"site_id": db.to_value(site_id)},
        ConsistentRead=True,
    )
    item = db.from_item(response["Item"]) if "Item" in response else None
    if item is None or item.get("type") != expected_type.value:
        label = "point" if expected_type is SiteType.POINT else "shelter"
        raise NotFound(f"No {label} with this ID.", {"site_id": site_id})
    return item


def require_item(region: dict[str, Any], item_type: str) -> None:
    if item_type not in region.get("item_types", []):
        raise NotFound(
            "This item is not offered in the region.",
            {"region_id": region["region_id"], "item_type": item_type},
        )


def site_with_region(
    client: Any,
    settings: Settings,
    site_id: str,
    expected_type: SiteType,
    item_type: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load a site of the expected type and its region; check the item."""
    site = get_site(client, settings, site_id, expected_type)
    region = get_region(client, settings, site["region_id"])
    require_item(region, item_type)
    return site, region
