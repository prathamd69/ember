"""GET /v1/runs/suggest: load once, plan in memory, return. Read-only.

Reads: volunteer (GetItem), region (GetItem), then sites, stock and needs
by_region, and the volunteer's claims by_volunteer. No writes, no holds.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from core import db
from core.allocation import plan_run, remaining_capacity, severe_cold
from core.board import _by_region
from core.config import Settings
from core.errors import NotFound
from core.models import RunSuggestion, SuggestedStop
from core.serializers import site_public
from core.sites import get_region


def _now() -> datetime:
    return datetime.now(UTC)


def _volunteer(client: Any, settings: Settings, volunteer_id: str) -> dict:
    response = client.get_item(
        TableName=settings.table("volunteers"),
        Key={"volunteer_id": db.to_value(volunteer_id)},
        ConsistentRead=True,
    )
    if "Item" not in response:
        raise NotFound("No volunteer with this ID.", {"volunteer_id": volunteer_id})
    return db.from_item(response["Item"])


def _volunteer_claims(client: Any, settings: Settings, volunteer_id: str) -> list:
    return list(
        db.query_all(
            client,
            TableName=settings.table("claims"),
            IndexName="by_volunteer",
            KeyConditionExpression="#v = :v",
            ExpressionAttributeNames={"#v": "volunteer_id"},
            ExpressionAttributeValues={":v": db.to_value(volunteer_id)},
        )
    )


def suggest_run(
    client: Any,
    settings: Settings,
    volunteer_id: str,
    lat: float,
    lon: float,
    now: Callable[[], datetime] = _now,
) -> RunSuggestion:
    volunteer = _volunteer(client, settings, volunteer_id)
    capacity = remaining_capacity(
        int(volunteer["vehicle_capacity"]),
        _volunteer_claims(client, settings, volunteer_id),
    )
    if capacity <= 0:
        return RunSuggestion(stops=[])
    region_id = volunteer["region_id"]
    region = get_region(client, settings, region_id)
    sites = {s["site_id"]: s for s in _by_region(client, settings, "sites", region_id)}
    legs = plan_run(
        origin=(lat, lon),
        capacity=capacity,
        sites=sites,
        stock=_by_region(client, settings, "stock", region_id),
        needs=_by_region(client, settings, "needs", region_id),
        item_types=list(region.get("item_types", [])),
        severe=severe_cold(region, now()),
    )
    return RunSuggestion(
        stops=[
            SuggestedStop(
                point=site_public(sites[leg.point_id]),
                shelter=site_public(sites[leg.shelter_id]),
                item_type=leg.item_type,
                qty=leg.qty,
                km=leg.km,
            )
            for leg in legs
        ]
    )
