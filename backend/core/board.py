"""Regional reads for the picker and the live board.

Board data comes from GSIs, which can lag slightly. That is fine for display:
no write is ever authorised from these reads.
"""

from collections.abc import Callable
from typing import Any

from core import db
from core.clock import utc_now_iso
from core.config import Settings
from core.models import Board, RegionSummary, VolunteerSummary
from core.serializers import (
    need_public,
    region_cold_index,
    region_public,
    site_public,
    stock_public,
    volunteer_public,
)
from core.sites import get_region


def _by_region(
    client: Any, settings: Settings, table: str, region_id: str
) -> list[dict]:
    return list(
        db.query_all(
            client,
            TableName=settings.table(table),
            IndexName="by_region",
            KeyConditionExpression="#r = :r",
            ExpressionAttributeNames={"#r": "region_id"},
            ExpressionAttributeValues={":r": db.to_value(region_id)},
        )
    )


def list_regions(client: Any, settings: Settings) -> list[RegionSummary]:
    """Small paginated scan: the only scan on a normal request path."""
    rows = db.scan_all(client, TableName=settings.table("regions"))
    return sorted((region_public(r) for r in rows), key=lambda r: r.region_id)


def list_volunteers(
    client: Any, settings: Settings, region_id: str
) -> list[VolunteerSummary]:
    get_region(client, settings, region_id)  # 404 for an unknown region
    rows = _by_region(client, settings, "volunteers", region_id)
    return sorted(
        (volunteer_public(r) for r in rows), key=lambda v: (v.name, v.volunteer_id)
    )


def get_board(
    client: Any,
    settings: Settings,
    region_id: str,
    now: Callable[[], str] = utc_now_iso,
) -> Board:
    region = get_region(client, settings, region_id)
    cold = region_cold_index(region)
    sites = sorted(
        (site_public(r) for r in _by_region(client, settings, "sites", region_id)),
        key=lambda s: (s.type, s.name, s.site_id),
    )
    stock = sorted(
        (stock_public(r) for r in _by_region(client, settings, "stock", region_id)),
        key=lambda r: (r.point_id, r.item_type),
    )
    needs = sorted(
        (
            need_public(r, cold)
            for r in _by_region(client, settings, "needs", region_id)
        ),
        key=lambda n: (-n.priority, n.shelter_id, n.item_type),
    )
    return Board(
        region=region_public(region),
        sites=sites,
        stock=stock,
        needs=needs,
        cold_index=cold,
        as_of=now(),
    )
