"""Need-change alerts (spec 7.2). Advisory only: nothing is reserved or moved.

Flow for one needs-stream record:
1. Keep only MODIFY records where need_remaining ROSE and the cause was a
   shelter edit (change_kind SHELTER_EDIT). A cancel or an expiry also raises
   need_remaining, but that is stock coming back, not a new request.
2. Strongly re-read the need row; nothing to do if it is already covered.
3. Find volunteers with CLAIMED or PICKED_UP work in the same region.
4. For each, pick the stocked point with the smallest estimated detour from
   their position to the point, the shelter, then their planned destination.
5. Conditionally insert one alert per volunteer and change. A replay reads
   the existing row instead of making a second one.
6. If ALERT_TOPIC_ARN is set, publish PENDING alerts to SNS and mark them SENT.
   SNS success is not a delivery receipt, and a crash between publish and the
   status update can repeat an email (in-app alerts never repeat).
"""

import logging
from collections.abc import Callable
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from core import db
from core.config import Settings
from core.geo import ROAD_FACTOR, haversine_km
from core.ids import new_id
from core.models import Alert, AlertPayload
from core.needs import SHELTER_EDIT

logger = logging.getLogger("ember")
_clients: dict[str, Any] = {}

ACTIVE = ("CLAIMED", "PICKED_UP")
ALERT_LIST_LIMIT = 50
PENDING, SENT = "PENDING", "SENT"


# ---------------------------------------------------------------- clients


def get_sns_client(settings: Settings) -> Any:
    if "sns" not in _clients:
        settings.require_database()  # same explicit-config rule as DynamoDB
        _clients["sns"] = boto3.client(
            "sns",
            region_name=settings.aws_region,
            config=Config(retries={"total_max_attempts": 2, "mode": "standard"}),
        )
    return _clients["sns"]


def reset_client() -> None:
    _clients.clear()


# ---------------------------------------------------------------- filtering


def need_increase(record: dict[str, Any]) -> tuple[dict, int] | None:
    """Return (new_image, increase) for a shelter-driven rise, else None."""
    if record.get("eventName") != "MODIFY":
        return None
    data = record.get("dynamodb", {})
    if "NewImage" not in data or "OldImage" not in data:
        return None
    new = db.from_item(data["NewImage"])
    old = db.from_item(data["OldImage"])
    if new.get("change_kind") != SHELTER_EDIT or not new.get("change_id"):
        return None
    increase = int(new.get("need_remaining", 0)) - int(old.get("need_remaining", 0))
    if increase <= 0:
        return None
    return new, increase


# ---------------------------------------------------------------- reads


def _get(client: Any, settings: Settings, table: str, key: dict) -> dict | None:
    response = client.get_item(
        TableName=settings.table(table),
        Key={k: db.to_value(v) for k, v in key.items()},
        ConsistentRead=True,
    )
    return db.from_item(response["Item"]) if "Item" in response else None


def _active_claims(client: Any, settings: Settings, region_id: str) -> list[dict]:
    return list(
        db.query_all(
            client,
            TableName=settings.table("claims"),
            IndexName="by_region",
            KeyConditionExpression="#r = :r",
            FilterExpression="#s IN (:c, :p)",
            ExpressionAttributeNames={"#r": "region_id", "#s": "status"},
            ExpressionAttributeValues={
                ":r": db.to_value(region_id),
                ":c": db.to_value(ACTIVE[0]),
                ":p": db.to_value(ACTIVE[1]),
            },
        )
    )


def _stocked_points(
    client: Any, settings: Settings, region_id: str, item_type: str
) -> list[dict]:
    return list(
        db.query_all(
            client,
            TableName=settings.table("stock"),
            IndexName="by_region",
            KeyConditionExpression="#r = :r",
            FilterExpression="#i = :i AND #a > :zero",
            ExpressionAttributeNames={
                "#r": "region_id",
                "#i": "item_type",
                "#a": "available",
            },
            ExpressionAttributeValues={
                ":r": db.to_value(region_id),
                ":i": db.to_value(item_type),
                ":zero": db.to_value(0),
            },
        )
    )


# ---------------------------------------------------------------- planning


def _position(row: dict | None) -> tuple[float, float] | None:
    """A sensible (lat, lon) or None."""
    if not row:
        return None
    lat, lon = row.get("lat"), row.get("lon")
    if not isinstance(lat, int | float) or not isinstance(lon, int | float):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return (float(lat), float(lon))


def detour_km(
    origin: tuple[float, float],
    point: tuple[float, float],
    shelter: tuple[float, float],
    destination: tuple[float, float],
) -> float:
    """Estimated extra km: origin -> point -> shelter -> destination, minus
    origin -> destination, times the road factor. Never negative."""
    via = (
        haversine_km(*origin, *point)
        + haversine_km(*point, *shelter)
        + haversine_km(*shelter, *destination)
    )
    direct = haversine_km(*origin, *destination)
    return max(0.0, ROAD_FACTOR * (via - direct))


def _best_point(
    origin: tuple[float, float],
    shelter: tuple[float, float],
    destination: tuple[float, float],
    points: list[tuple[dict, tuple[float, float]]],
) -> tuple[dict, float] | None:
    best = None
    for stock_row, pos in points:
        km = detour_km(origin, pos, shelter, destination)
        key = (km, stock_row["point_id"])
        if best is None or key < best[0]:
            best = (key, stock_row, km)
    return None if best is None else (best[1], best[2])


# ---------------------------------------------------------------- writes


def alert_sort_key(need_row: dict) -> str:
    """Collision-safe created_at: <need updated_at>#<change_id> (spec 7.2)."""
    return f"{need_row['updated_at']}#{need_row['change_id']}"


def _insert_alert(client: Any, settings: Settings, row: dict) -> dict:
    """Insert once; on a replay return the row that is already there."""
    try:
        client.put_item(
            TableName=settings.table("alerts"),
            Item=db.to_item(row),
            ConditionExpression="attribute_not_exists(volunteer_id)",
        )
        return row
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
    existing = _get(
        client,
        settings,
        "alerts",
        {"volunteer_id": row["volunteer_id"], "created_at": row["created_at"]},
    )
    return existing or row


def _publish(client: Any, sns: Any, settings: Settings, row: dict) -> bool:
    """Publish a PENDING alert, then mark it SENT. Raises if SNS fails."""
    if row.get("publish_state") != PENDING:
        return False
    sns.publish(
        TopicArn=settings.alert_topic_arn,
        Subject="Ember: a shelter needs more",
        Message=row["message"],
        MessageAttributes={
            "volunteer_id": {"DataType": "String", "StringValue": row["volunteer_id"]}
        },
    )
    try:
        client.update_item(
            TableName=settings.table("alerts"),
            Key={
                "volunteer_id": db.to_value(row["volunteer_id"]),
                "created_at": db.to_value(row["created_at"]),
            },
            UpdateExpression="SET #ps = :sent",
            ConditionExpression="#ps = :pending",
            ExpressionAttributeNames={"#ps": "publish_state"},
            ExpressionAttributeValues={
                ":sent": db.to_value(SENT),
                ":pending": db.to_value(PENDING),
            },
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
    return True


def process_record(
    client: Any,
    settings: Settings,
    record: dict[str, Any],
    sns: Any = None,
    make_id: Callable[[], str] = new_id,
) -> dict[str, int]:
    """Handle one needs-stream record. Raises on a failure worth retrying."""
    result = {"alerts": 0, "published": 0}
    found = need_increase(record)
    if found is None:
        return result
    event_row, increase = found
    shelter_id, item_type = event_row["shelter_id"], event_row["item_type"]
    region_id = event_row["region_id"]

    current = _get(
        client, settings, "needs", {"shelter_id": shelter_id, "item_type": item_type}
    )
    if not current or int(current.get("need_remaining", 0)) <= 0:
        return result
    extra_need = min(increase, int(current["need_remaining"]))

    shelter = _get(client, settings, "sites", {"site_id": shelter_id})
    shelter_pos = _position(shelter)
    if shelter_pos is None:
        return result
    sites: dict[str, dict | None] = {}

    def site(site_id: str) -> dict | None:
        if site_id not in sites:
            sites[site_id] = _get(client, settings, "sites", {"site_id": site_id})
        return sites[site_id]

    points = []
    for row in _stocked_points(client, settings, region_id, item_type):
        pos = _position(site(row["point_id"]))
        if pos is not None:
            points.append((row, pos))
    if not points:
        return result

    # Newest active claim per volunteer = their planned destination.
    planned: dict[str, dict] = {}
    for claim in _active_claims(client, settings, region_id):
        vid = claim["volunteer_id"]
        if vid not in planned or claim["created_at"] > planned[vid]["created_at"]:
            planned[vid] = claim

    for vid in sorted(planned):
        volunteer = _get(client, settings, "volunteers", {"volunteer_id": vid})
        origin = _position(volunteer)
        destination = _position(site(planned[vid]["shelter_id"]))
        if origin is None or destination is None:
            continue  # no sensible origin: skip rather than guess
        best = _best_point(origin, shelter_pos, destination, points)
        if best is None:
            continue
        stock_row, km = best
        payload = AlertPayload(
            shelter_id=shelter_id,
            item_type=item_type,
            extra_qty=min(extra_need, int(stock_row["available"])),
            suggested_point_id=stock_row["point_id"],
            extra_km=round(km, 2),
        )
        point_name = (site(stock_row["point_id"]) or {}).get("name", "a nearby point")
        message = (
            f"{shelter.get('name', 'A shelter')} needs {payload.extra_qty} more "
            f"{item_type}. Pick up at {point_name}: about {payload.extra_km} km "
            "extra (estimate, not live traffic)."
        )
        row = _insert_alert(
            client,
            settings,
            {
                "volunteer_id": vid,
                "created_at": alert_sort_key(event_row),
                "alert_id": make_id(),
                "type": "NEED_CHANGED",
                "message": message,
                "payload": payload.model_dump(),
                "read": False,
                "event_time": event_row["updated_at"],
                "source_change_id": event_row["change_id"],
                "publish_state": PENDING,
            },
        )
        result["alerts"] += 1
        if settings.alert_topic_arn and sns is not None:
            result["published"] += int(_publish(client, sns, settings, row))
    return result


# ---------------------------------------------------------------- API read


def alert_public(row: dict[str, Any]) -> Alert:
    created = row.get("event_time") or row["created_at"].split("#", 1)[0]
    return Alert(
        alert_id=row["alert_id"],
        type=row["type"],
        message=row["message"],
        payload=AlertPayload(**row["payload"]),
        created_at=created,
    )


def list_alerts(
    client: Any, settings: Settings, volunteer_id: str, limit: int = ALERT_LIST_LIMIT
) -> list[Alert]:
    rows = db.query_all(
        client,
        limit=limit,
        TableName=settings.table("alerts"),
        KeyConditionExpression="#v = :v",
        ExpressionAttributeNames={"#v": "volunteer_id"},
        ExpressionAttributeValues={":v": db.to_value(volunteer_id)},
        ScanIndexForward=False,
        Limit=limit,
    )
    return [alert_public(r) for r in rows]
