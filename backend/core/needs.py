"""Shelter need writes: signed deltas that can never take need below zero."""

import logging
from collections.abc import Callable
from typing import Any

from botocore.exceptions import ClientError

from core import db
from core.clock import utc_now_iso
from core.config import Settings
from core.errors import NeedBelowZero, NotFound
from core.ids import new_id
from core.models import SiteType
from core.sites import site_with_region

logger = logging.getLogger("ember")

SHELTER_EDIT = "SHELTER_EDIT"


def adjust_need(
    client: Any,
    settings: Settings,
    shelter_id: str,
    item_type: str,
    delta: int,
    urgency: int | None = None,
    now: Callable[[], str] = utc_now_iso,
    make_id: Callable[[], str] = new_id,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Add a signed delta to need_remaining. Returns (need_row, region).

    - in_transit is never touched by a shelter edit.
    - urgency changes only when supplied.
    - change_kind/change_id are stamped for the P1 alert stream.
    - Call with a single-attempt client: a blind retry could double-apply.
    """
    if isinstance(delta, bool) or not isinstance(delta, int):
        raise TypeError("delta must be an integer")
    if delta == 0 and urgency is None:
        raise ValueError("delta may be 0 only with urgency")
    site, region = site_with_region(
        client, settings, shelter_id, SiteType.SHELTER, item_type
    )

    names = {
        "#need": "need_remaining",
        "#updated_at": "updated_at",
        "#kind": "change_kind",
        "#cid": "change_id",
        "#shelter_id": "shelter_id",
        "#region_id": "region_id",
    }
    values = {
        ":delta": db.to_value(delta),
        ":now": db.to_value(now()),
        ":kind": db.to_value(SHELTER_EDIT),
        ":cid": db.to_value(make_id()),
        ":region": db.to_value(site["region_id"]),
    }
    sets = [
        "#need = #need + :delta",
        "#updated_at = :now",
        "#kind = :kind",
        "#cid = :cid",
    ]
    condition = "attribute_exists(#shelter_id) AND #region_id = :region"
    if delta < 0:
        condition += " AND #need >= :needed"
        values[":needed"] = db.to_value(-delta)
    if urgency is not None:
        sets.append("#urgency = :urgency")
        names["#urgency"] = "urgency"
        values[":urgency"] = db.to_value(urgency)

    key = {"shelter_id": db.to_value(shelter_id), "item_type": db.to_value(item_type)}
    try:
        response = client.update_item(
            TableName=settings.table("needs"),
            Key=key,
            UpdateExpression="SET " + ", ".join(sets),
            ConditionExpression=condition,
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise _explain_rejection(
                client, settings, key, site["region_id"], delta
            ) from None
        logger.warning(
            "RECONCILE need outcome unknown shelter=%s item=%s delta=%s",
            shelter_id,
            item_type,
            delta,
        )
        raise
    return db.from_item(response["Attributes"]), region


def _explain_rejection(
    client: Any, settings: Settings, key: dict, region_id: str, delta: int
) -> Exception:
    """Re-read the row (strongly) to report the real reason for a failed condition."""
    current = client.get_item(
        TableName=settings.table("needs"), Key=key, ConsistentRead=True
    )
    row = db.from_item(current["Item"]) if "Item" in current else None
    if row is None or row.get("region_id") != region_id:
        return NotFound("No need row for this shelter and item.", db.from_item(key))
    return NeedBelowZero(
        details={"need_remaining": row.get("need_remaining", 0), "delta": delta}
    )
