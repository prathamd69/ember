"""Claim engine: atomic reservation, safe replays and guarded state changes.

Rules (spec sections 5 and 6):
- A claim is ONE transact_write_items: stock, need and the claim row change
  together or not at all. DynamoDB conditions are the only authority.
- The same claim_id with the same owner and payload is a replay: return the
  stored claim, never reserve twice.
- Before reporting a shortage, strongly re-read the claim (an earlier attempt
  may have committed) and then the balance rows.
- Transient conflicts and throttling get a bounded, jittered retry.
- Every transition guards the expected status (and owner) at write time.
"""

import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from core import db
from core.clock import to_iso
from core.config import Settings
from core.errors import (
    ConfigError,
    Forbidden,
    InsufficientStock,
    InvalidState,
    NeedAlreadyCovered,
    NotFound,
    QtyMismatch,
    RetryLater,
)
from core.ids import new_id
from core.models import ClaimStatus, SiteType
from core.sites import get_region, get_site, require_item

logger = logging.getLogger("ember")

MAX_ATTEMPTS = 3
DEFAULT_TTL_SECONDS = 900
REQUEST_FIELDS = ("volunteer_id", "point_id", "shelter_id", "item_type", "qty")
RETRYABLE = {
    "TransactionConflict",
    "TransactionConflictException",
    "TransactionInProgressException",
    "ThrottlingError",
    "ThrottlingException",
    "ProvisionedThroughputExceeded",
    "ProvisionedThroughputExceededException",
    "RequestLimitExceeded",
    "InternalServerError",
    "ServiceUnavailable",
}


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class Deps:
    """Injectable clock, sleep, randomness and IDs (tests replace these)."""

    now: Callable[[], datetime] = _utc_now
    sleep: Callable[[float], None] = time.sleep
    rand: Callable[[], float] = random.random
    make_id: Callable[[], str] = new_id
    max_attempts: int = MAX_ATTEMPTS
    sleeps: list[float] = field(default_factory=list)

    def backoff(self, attempt: int) -> None:
        delay = min(1.0, 0.05 * (2**attempt) * (0.5 + self.rand()))
        self.sleeps.append(delay)
        self.sleep(delay)


# ---------------------------------------------------------------- reads


def get_claim(client: Any, settings: Settings, claim_id: str) -> dict[str, Any] | None:
    response = client.get_item(
        TableName=settings.table("claims"),
        Key={"claim_id": db.to_value(claim_id)},
        ConsistentRead=True,
    )
    return db.from_item(response["Item"]) if "Item" in response else None


def _get_row(client: Any, settings: Settings, table: str, key: dict) -> dict | None:
    response = client.get_item(
        TableName=settings.table(table),
        Key={k: db.to_value(v) for k, v in key.items()},
        ConsistentRead=True,
    )
    return db.from_item(response["Item"]) if "Item" in response else None


def _error_code(exc: Exception) -> tuple[str, list[str]]:
    if isinstance(exc, ClientError):
        reasons = [
            r.get("Code", "None") for r in exc.response.get("CancellationReasons", [])
        ]
        return exc.response["Error"]["Code"], reasons
    return "Timeout", []  # BotoCoreError: connection or read timeout, outcome unknown


# ---------------------------------------------------------------- create


def _check_replay(stored: dict, request: dict, actor_id: str) -> dict:
    if stored["volunteer_id"] != actor_id:
        raise Forbidden("This claim belongs to another volunteer.")
    if any(stored.get(f) != request.get(f) for f in REQUEST_FIELDS):
        raise InvalidState(
            "This claim_id was already used for a different request.",
            {"reason": "CLAIM_ID_REUSED"},
        )
    return stored


def _validate_references(client: Any, settings: Settings, request: dict) -> dict:
    volunteer = _get_row(
        client, settings, "volunteers", {"volunteer_id": request["volunteer_id"]}
    )
    if volunteer is None:
        raise NotFound(
            "No volunteer with this ID.", {"volunteer_id": request["volunteer_id"]}
        )
    point = get_site(client, settings, request["point_id"], SiteType.POINT)
    shelter = get_site(client, settings, request["shelter_id"], SiteType.SHELTER)
    region_id = volunteer["region_id"]
    if point["region_id"] != region_id or shelter["region_id"] != region_id:
        raise NotFound(
            "The volunteer, point and shelter must be in the same region.",
            {
                "volunteer_region": region_id,
                "point_region": point["region_id"],
                "shelter_region": shelter["region_id"],
            },
        )
    region = get_region(client, settings, region_id)
    require_item(region, request["item_type"])
    return region


def _create_items(settings: Settings, claim: dict, change_id: str) -> list[dict]:
    """Positions: 0 stock, 1 need, 2 claim. Do not reorder (reason mapping)."""
    q = db.to_value(claim["qty"])
    now = db.to_value(claim["created_at"])
    region = db.to_value(claim["region_id"])
    item = db.to_value(claim["item_type"])
    return [
        {
            "Update": {
                "TableName": settings.table("stock"),
                "Key": {"point_id": db.to_value(claim["point_id"]), "item_type": item},
                "UpdateExpression": "SET #avail = #avail - :q, #res = #res + :q, #upd = :now",
                "ConditionExpression": (
                    "attribute_exists(#pk) AND #region = :region AND #avail >= :q"
                ),
                "ExpressionAttributeNames": {
                    "#avail": "available",
                    "#res": "reserved",
                    "#upd": "updated_at",
                    "#pk": "point_id",
                    "#region": "region_id",
                },
                "ExpressionAttributeValues": {":q": q, ":now": now, ":region": region},
            }
        },
        {
            "Update": {
                "TableName": settings.table("needs"),
                "Key": {
                    "shelter_id": db.to_value(claim["shelter_id"]),
                    "item_type": item,
                },
                "UpdateExpression": (
                    "SET #need = #need - :q, #transit = #transit + :q, #upd = :now, "
                    "#kind = :kind, #cid = :cid"
                ),
                "ConditionExpression": (
                    "attribute_exists(#pk) AND #region = :region AND #need >= :q"
                ),
                "ExpressionAttributeNames": {
                    "#need": "need_remaining",
                    "#transit": "in_transit",
                    "#upd": "updated_at",
                    "#kind": "change_kind",
                    "#cid": "change_id",
                    "#pk": "shelter_id",
                    "#region": "region_id",
                },
                "ExpressionAttributeValues": {
                    ":q": q,
                    ":now": now,
                    ":region": region,
                    ":kind": db.to_value("CLAIM"),
                    ":cid": db.to_value(change_id),
                },
            }
        },
        {
            "Put": {
                "TableName": settings.table("claims"),
                "Item": db.to_item(claim),
                "ConditionExpression": "attribute_not_exists(#id)",
                "ExpressionAttributeNames": {"#id": "claim_id"},
            }
        },
    ]


def _raise_if_genuine_shortage(client: Any, settings: Settings, claim: dict) -> None:
    """Strongly re-read balances. Raise the real reason, or return to retry."""
    item = claim["item_type"]
    stock = _get_row(
        client, settings, "stock", {"point_id": claim["point_id"], "item_type": item}
    )
    need = _get_row(
        client,
        settings,
        "needs",
        {"shelter_id": claim["shelter_id"], "item_type": item},
    )
    region_id = claim["region_id"]
    if stock is None or stock.get("region_id") != region_id:
        raise NotFound(
            "No stock row for this point and item.", {"point_id": claim["point_id"]}
        )
    if need is None or need.get("region_id") != region_id:
        raise NotFound(
            "No need row for this shelter and item.",
            {"shelter_id": claim["shelter_id"]},
        )
    if stock["available"] < claim["qty"]:  # precedence: stock, then need
        raise InsufficientStock(details={"available": stock["available"]})
    if need["need_remaining"] < claim["qty"]:
        raise NeedAlreadyCovered(details={"need_remaining": need["need_remaining"]})


def create_claim(
    client: Any,
    settings: Settings,
    request: dict[str, Any],
    actor_id: str,
    deps: Deps | None = None,
) -> tuple[dict[str, Any], bool]:
    """Reserve qty for one volunteer from one point to one shelter.

    Returns (claim_row, created). created=False means a matching replay (HTTP 200).
    """
    deps = deps or Deps()
    if settings.strict_capacity:
        raise ConfigError("STRICT_CAPACITY is not implemented; leave it off.")
    if request["volunteer_id"] != actor_id:
        raise Forbidden("Volunteers can only claim for themselves.")

    stored = get_claim(client, settings, request["claim_id"])
    if stored is not None:
        return _check_replay(stored, request, actor_id), False

    region = _validate_references(client, settings, request)
    ttl = (
        settings.claim_ttl_seconds
        or region.get("claim_ttl_seconds")
        or DEFAULT_TTL_SECONDS
    )
    our_timestamps: set[str] = set()

    for attempt in range(deps.max_attempts):
        created = deps.now()
        created_iso = to_iso(created)
        our_timestamps.add(created_iso)
        claim = {
            "claim_id": request["claim_id"],
            **{f: request[f] for f in REQUEST_FIELDS},
            "region_id": region["region_id"],
            "status": ClaimStatus.CLAIMED.value,
            "created_at": created_iso,
            "updated_at": created_iso,
            "expires_at": to_iso(created + timedelta(seconds=int(ttl))),
            "expiry_enabled": bool(settings.claim_timer_arn),
            "capacity_debited": False,
        }
        try:
            client.transact_write_items(
                TransactItems=_create_items(settings, claim, deps.make_id())
            )
            return claim, True
        except (ClientError, BotoCoreError) as exc:
            code, reasons = _error_code(exc)
            if code not in RETRYABLE | {"TransactionCanceledException", "Timeout"}:
                raise

        # Reconcile: an earlier attempt (ours or a duplicate request) may have won.
        stored = get_claim(client, settings, request["claim_id"])
        if stored is not None:
            _check_replay(stored, request, actor_id)
            return stored, stored["created_at"] in our_timestamps

        if code == "TransactionCanceledException" and not RETRYABLE & set(reasons):
            _raise_if_genuine_shortage(client, settings, claim)
        if attempt + 1 < deps.max_attempts:
            deps.backoff(attempt)

    logger.warning(
        "Claim %s gave up after %s attempts", request["claim_id"], deps.max_attempts
    )
    raise RetryLater()


# ---------------------------------------------------------------- transitions


def _moves(
    table_key: str, moves: dict[str, int]
) -> tuple[list[str], list[str], dict, dict]:
    """Build SET parts and underflow guards for counter moves like {"reserved": -5}."""
    sets, guards, names, values = [], [], {}, {}
    for i, (attr, amount) in enumerate(moves.items()):
        names[f"#{table_key}{i}"] = attr
        values[f":{table_key}{i}"] = db.to_value(amount)
        sets.append(f"#{table_key}{i} = #{table_key}{i} + :{table_key}{i}")
        if amount < 0:
            values[f":{table_key}{i}min"] = db.to_value(-amount)
            guards.append(f"#{table_key}{i} >= :{table_key}{i}min")
    return sets, guards, names, values


def _balance_update(
    settings: Settings,
    table: str,
    key: dict,
    moves: dict[str, int],
    now: str,
    extra: dict,
) -> dict:
    sets, guards, names, values = _moves("m", moves)
    names.update({"#upd": "updated_at", "#pk": next(iter(key))})
    values[":now"] = db.to_value(now)
    sets.append("#upd = :now")
    for i, (attr, val) in enumerate(extra.items()):
        names[f"#x{i}"] = attr
        values[f":x{i}"] = db.to_value(val)
        sets.append(f"#x{i} = :x{i}")
    return {
        "Update": {
            "TableName": settings.table(table),
            "Key": {k: db.to_value(v) for k, v in key.items()},
            "UpdateExpression": "SET " + ", ".join(sets),
            "ConditionExpression": " AND ".join(["attribute_exists(#pk)", *guards]),
            "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": values,
        }
    }


def _apply_transition(
    client: Any,
    settings: Settings,
    claim: dict,
    *,
    expected: ClaimStatus,
    new_status: ClaimStatus,
    owner: str | None,
    owner_field: str = "volunteer_id",
    deps: Deps,
    stock_moves: dict[str, int] | None = None,
    need_moves: dict[str, int] | None = None,
    change_kind: str | None = None,
    claim_extra: dict | None = None,
    expiry: str | None = None,  # "before" (must be unexpired) or "after" (must be due)
) -> dict:
    for attempt in range(deps.max_attempts):
        now = to_iso(deps.now())
        names = {"#status": "status", "#upd": "updated_at"}
        values = {
            ":new": db.to_value(new_status.value),
            ":expected": db.to_value(expected.value),
            ":now": db.to_value(now),
        }
        sets = ["#status = :new", "#upd = :now"]
        conditions = ["#status = :expected"]
        if owner is not None:
            names["#owner"] = owner_field
            values[":owner"] = db.to_value(owner)
            conditions.append("#owner = :owner")
        if expiry:
            names["#exp"] = "expires_at"
            conditions.append("#exp > :now" if expiry == "before" else "#exp <= :now")
        for i, (attr, val) in enumerate((claim_extra or {}).items()):
            names[f"#c{i}"] = attr
            values[f":c{i}"] = db.to_value(val)
            sets.append(f"#c{i} = :c{i}")

        items = [
            {
                "Update": {
                    "TableName": settings.table("claims"),
                    "Key": {"claim_id": db.to_value(claim["claim_id"])},
                    "UpdateExpression": "SET " + ", ".join(sets),
                    "ConditionExpression": " AND ".join(conditions),
                    "ExpressionAttributeNames": names,
                    "ExpressionAttributeValues": values,
                }
            }
        ]
        item = claim["item_type"]
        if stock_moves:
            key = {"point_id": claim["point_id"], "item_type": item}
            items.append(_balance_update(settings, "stock", key, stock_moves, now, {}))
        if need_moves:
            key = {"shelter_id": claim["shelter_id"], "item_type": item}
            markers = {"change_kind": change_kind, "change_id": deps.make_id()}
            items.append(
                _balance_update(settings, "needs", key, need_moves, now, markers)
            )

        try:
            client.transact_write_items(TransactItems=items)
            return {
                **claim,
                **(claim_extra or {}),
                "status": new_status.value,
                "updated_at": now,
            }
        except (ClientError, BotoCoreError) as exc:
            code, reasons = _error_code(exc)
            if code not in RETRYABLE | {"TransactionCanceledException", "Timeout"}:
                raise

        current = get_claim(client, settings, claim["claim_id"])
        if current is None:
            raise NotFound("Claim not found.")
        if current["status"] == new_status.value and code in RETRYABLE | {"Timeout"}:
            return current  # our ambiguous write committed
        if current["status"] != expected.value:
            raise InvalidState(details={"status": current["status"]})
        if code == "TransactionCanceledException" and not RETRYABLE & set(reasons):
            if expiry and reasons and reasons[0] == "ConditionalCheckFailed":
                raise InvalidState("The claim's deadline does not allow this action.")
            logger.error(
                "INVARIANT balance guard failed for claim %s reasons=%s",
                claim["claim_id"],
                reasons,
            )
            raise RuntimeError("Balance guard failed during a claim transition.")
        if attempt + 1 < deps.max_attempts:
            deps.backoff(attempt)
    raise RetryLater()


def _load_owned(client: Any, settings: Settings, claim_id: str, actor_id: str) -> dict:
    claim = get_claim(client, settings, claim_id)
    if claim is None:
        raise NotFound("Claim not found.", {"claim_id": claim_id})
    if claim["volunteer_id"] != actor_id:
        raise Forbidden("This claim belongs to another volunteer.")
    return claim


def _require_status(claim: dict, expected: ClaimStatus) -> None:
    if claim["status"] != expected.value:
        raise InvalidState(
            details={"status": claim["status"], "required": expected.value}
        )


def pickup_claim(
    client: Any,
    settings: Settings,
    claim_id: str,
    actor_id: str,
    deps: Deps | None = None,
) -> dict:
    """CLAIMED -> PICKED_UP. No stock movement."""
    deps = deps or Deps()
    claim = _load_owned(client, settings, claim_id, actor_id)
    _require_status(claim, ClaimStatus.CLAIMED)
    expiry = None
    if claim.get("expiry_enabled"):
        if to_iso(deps.now()) >= claim["expires_at"]:
            raise InvalidState("The claim has expired.", {"status": claim["status"]})
        expiry = "before"
    return _apply_transition(
        client,
        settings,
        claim,
        expected=ClaimStatus.CLAIMED,
        new_status=ClaimStatus.PICKED_UP,
        owner=actor_id,
        deps=deps,
        expiry=expiry,
    )


def _release_moves(qty: int) -> tuple[dict, dict]:
    return (
        {"reserved": -qty, "available": qty},
        {"in_transit": -qty, "need_remaining": qty},
    )


def cancel_claim(
    client: Any,
    settings: Settings,
    claim_id: str,
    actor_id: str,
    deps: Deps | None = None,
) -> dict:
    """CLAIMED -> CANCELLED, returning goods to the point and demand to the shelter."""
    deps = deps or Deps()
    claim = _load_owned(client, settings, claim_id, actor_id)
    _require_status(claim, ClaimStatus.CLAIMED)
    stock_moves, need_moves = _release_moves(claim["qty"])
    return _apply_transition(
        client,
        settings,
        claim,
        expected=ClaimStatus.CLAIMED,
        new_status=ClaimStatus.CANCELLED,
        owner=actor_id,
        deps=deps,
        stock_moves=stock_moves,
        need_moves=need_moves,
        change_kind="CANCEL",
    )


def deliver_claim(
    client: Any,
    settings: Settings,
    claim_id: str,
    actor_id: str,
    qty_reported: int,
    deps: Deps | None = None,
) -> dict:
    """PICKED_UP -> DELIVERED. Always moves the stored qty, never the reported one."""
    deps = deps or Deps()
    claim = _load_owned(client, settings, claim_id, actor_id)
    _require_status(claim, ClaimStatus.PICKED_UP)
    q = claim["qty"]
    if qty_reported != q:
        raise QtyMismatch(details={"qty": q, "qty_reported": qty_reported})
    return _apply_transition(
        client,
        settings,
        claim,
        expected=ClaimStatus.PICKED_UP,
        new_status=ClaimStatus.DELIVERED,
        owner=actor_id,
        deps=deps,
        stock_moves={"reserved": -q, "delivered": q},
        need_moves={"in_transit": -q, "delivered": q},
        change_kind="DELIVER",
        claim_extra={"qty_reported": qty_reported},
    )


def release_expired_claim(
    client: Any, settings: Settings, claim_id: str, deps: Deps | None = None
) -> str:
    """Timer/sweep entry point. Safe to call any number of times.

    Returns EXPIRED, or a no-op outcome: NOT_FOUND, NOOP_STATUS,
    NOOP_EXPIRY_DISABLED, NOT_DUE.
    """
    deps = deps or Deps()
    claim = get_claim(client, settings, claim_id)
    if claim is None:
        return "NOT_FOUND"
    if claim["status"] != ClaimStatus.CLAIMED.value:
        return "NOOP_STATUS"
    if not claim.get("expiry_enabled"):
        return "NOOP_EXPIRY_DISABLED"
    if to_iso(deps.now()) < claim["expires_at"]:
        return "NOT_DUE"
    stock_moves, need_moves = _release_moves(claim["qty"])
    try:
        _apply_transition(
            client,
            settings,
            claim,
            expected=ClaimStatus.CLAIMED,
            new_status=ClaimStatus.EXPIRED,
            owner=None,
            deps=deps,
            stock_moves=stock_moves,
            need_moves=need_moves,
            change_kind="EXPIRE",
            expiry="after",
        )
    except InvalidState:
        return "NOOP_STATUS"  # picked up or cancelled in the meantime
    return "EXPIRED"


def confirm_claim(
    client: Any,
    settings: Settings,
    claim_id: str,
    actor_id: str,
    qty_received: int,
    deps: Deps | None = None,
) -> dict:
    """P1: destination shelter confirms a DELIVERED claim.

    Matching count -> CONFIRMED. Any other count -> DISPUTED for coordinator
    review. Never moves stock or need: a dispute does not rewrite inventory.
    """
    deps = deps or Deps()
    claim = get_claim(client, settings, claim_id)
    if claim is None:
        raise NotFound("Claim not found.", {"claim_id": claim_id})
    if claim["shelter_id"] != actor_id:
        raise Forbidden("Only the destination shelter can confirm this claim.")
    _require_status(claim, ClaimStatus.DELIVERED)
    outcome = (
        ClaimStatus.CONFIRMED if qty_received == claim["qty"] else ClaimStatus.DISPUTED
    )
    return _apply_transition(
        client,
        settings,
        claim,
        expected=ClaimStatus.DELIVERED,
        new_status=outcome,
        owner=actor_id,
        owner_field="shelter_id",
        deps=deps,
        claim_extra={"qty_received": qty_received},
    )
