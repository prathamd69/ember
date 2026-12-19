"""Newest-first claim feeds for a volunteer, a shelter or a region."""

from typing import Any

from core import db
from core.config import Settings
from core.models import Claim, SiteType
from core.serializers import claim_public
from core.sites import get_region, get_site

FILTERED_PAGE_SIZE = 100


def _newest_first(
    client: Any,
    settings: Settings,
    index: str,
    key_attr: str,
    key_value: str,
    limit: int,
    shelter_id: str | None = None,
) -> list[Claim]:
    names = {"#k": key_attr}
    values = {":k": db.to_value(key_value)}
    request: dict[str, Any] = {
        "TableName": settings.table("claims"),
        "IndexName": index,
        "KeyConditionExpression": "#k = :k",
        "ScanIndexForward": False,
    }
    if shelter_id is None:
        request["Limit"] = limit
    else:
        # Filter is applied after each page is read, so pages may come back
        # empty; query_all keeps going until `limit` matches or the end.
        names["#s"] = "shelter_id"
        values[":s"] = db.to_value(shelter_id)
        request["FilterExpression"] = "#s = :s"
        request["Limit"] = FILTERED_PAGE_SIZE
    request["ExpressionAttributeNames"] = names
    request["ExpressionAttributeValues"] = values
    rows = db.query_all(client, limit=limit, **request)
    return [claim_public(r) for r in rows]


def volunteer_feed(
    client: Any, settings: Settings, volunteer_id: str, limit: int
) -> list[Claim]:
    return _newest_first(
        client, settings, "by_volunteer", "volunteer_id", volunteer_id, limit
    )


def shelter_feed(
    client: Any, settings: Settings, shelter_id: str, limit: int
) -> list[Claim]:
    """No by_shelter index in v1: query the shelter's region and filter."""
    shelter = get_site(client, settings, shelter_id, SiteType.SHELTER)
    return _newest_first(
        client,
        settings,
        "by_region",
        "region_id",
        shelter["region_id"],
        limit,
        shelter_id=shelter_id,
    )


def region_feed(
    client: Any, settings: Settings, region_id: str, limit: int
) -> list[Claim]:
    get_region(client, settings, region_id)
    return _newest_first(client, settings, "by_region", "region_id", region_id, limit)
