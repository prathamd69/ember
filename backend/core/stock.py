"""Point stock writes. Every write is one guarded, server-side atomic update."""

import logging
from collections.abc import Callable
from typing import Any

from botocore.exceptions import ClientError

from core import db
from core.clock import utc_now_iso
from core.config import Settings
from core.errors import NotFound
from core.models import SiteType
from core.sites import site_with_region

logger = logging.getLogger("ember")


def add_donation(
    client: Any,
    settings: Settings,
    point_id: str,
    item_type: str,
    qty: int,
    now: Callable[[], str] = utc_now_iso,
) -> dict[str, Any]:
    """Add qty to donated and available on an existing stock row.

    - No upsert: the row must already be seeded and belong to the same region.
    - Donor details are never stored on stock rows.
    - Call with a single-attempt client: a blind retry could double-count.
    """
    if isinstance(qty, bool) or not isinstance(qty, int) or qty <= 0:
        raise ValueError("qty must be a positive integer")
    site, _region = site_with_region(
        client, settings, point_id, SiteType.POINT, item_type
    )

    try:
        response = client.update_item(
            TableName=settings.table("stock"),
            Key={
                "point_id": db.to_value(point_id),
                "item_type": db.to_value(item_type),
            },
            UpdateExpression=(
                "SET #available = #available + :q, #donated = #donated + :q, "
                "#updated_at = :now"
            ),
            ConditionExpression="attribute_exists(#point_id) AND #region_id = :region",
            ExpressionAttributeNames={
                "#available": "available",
                "#donated": "donated",
                "#updated_at": "updated_at",
                "#point_id": "point_id",
                "#region_id": "region_id",
            },
            ExpressionAttributeValues={
                ":q": db.to_value(qty),
                ":now": db.to_value(now()),
                ":region": db.to_value(site["region_id"]),
            },
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise NotFound(
                "No stock row for this point and item.",
                {"point_id": point_id, "item_type": item_type},
            ) from None
        logger.warning(
            "RECONCILE donation outcome unknown point=%s item=%s qty=%s",
            point_id,
            item_type,
            qty,
        )
        raise
    return db.from_item(response["Attributes"])
