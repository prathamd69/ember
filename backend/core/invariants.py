"""Coordinator audit computed from real base-table rows (never hard-coded).

Checks for one region:
- NEGATIVE_BALANCE        any counter below zero
- POINT_BALANCE_MISMATCH  available + reserved + delivered != donated
- RESERVED_MISMATCH       stock.reserved != sum(qty) of active claims (point, item)
- IN_TRANSIT_MISMATCH     needs.in_transit != sum(qty) of active claims (shelter, item)
- ORPHAN_ACTIVE_CLAIM     an active claim whose stock or need row is missing

Reads use ConsistentRead scans of the base tables. This is a diagnostic for a
small demo dataset: keep it off the board polling path. Reads are not one
snapshot, so recheck suspected violations once writers settle. Any read error
propagates (HTTP 500): a failure must never look like a healthy result.
"""

from collections import defaultdict
from collections.abc import Callable
from typing import Any

from core import db
from core.clock import utc_now_iso
from core.config import Settings
from core.models import ClaimStatus, InvariantReport, InvariantViolation
from core.sites import get_region

ACTIVE = {ClaimStatus.CLAIMED.value, ClaimStatus.PICKED_UP.value}
STOCK_COUNTERS = ("available", "reserved", "delivered", "donated")
NEED_COUNTERS = ("need_remaining", "in_transit", "delivered")


def _scan_region(
    client: Any, settings: Settings, table: str, region_id: str
) -> list[dict]:
    return list(
        db.scan_all(
            client,
            TableName=settings.table(table),
            ConsistentRead=True,
            FilterExpression="#r = :r",
            ExpressionAttributeNames={"#r": "region_id"},
            ExpressionAttributeValues={":r": db.to_value(region_id)},
        )
    )


def _violation(code: str, keys: dict, expected: int, actual: int) -> InvariantViolation:
    return InvariantViolation(
        code=code,
        keys={k: str(v) for k, v in keys.items()},
        expected=expected,
        actual=actual,
    )


def check_region(
    client: Any,
    settings: Settings,
    region_id: str,
    now: Callable[[], str] = utc_now_iso,
) -> InvariantReport:
    get_region(client, settings, region_id)
    stock = _scan_region(client, settings, "stock", region_id)
    needs = _scan_region(client, settings, "needs", region_id)
    claims = _scan_region(client, settings, "claims", region_id)
    violations: list[InvariantViolation] = []

    reserved_by: dict[tuple, int] = defaultdict(int)
    transit_by: dict[tuple, int] = defaultdict(int)
    for c in claims:
        if c.get("status") in ACTIVE:
            reserved_by[(c["point_id"], c["item_type"])] += c["qty"]
            transit_by[(c["shelter_id"], c["item_type"])] += c["qty"]

    stock_keys = set()
    for row in stock:
        key = {"point_id": row["point_id"], "item_type": row["item_type"]}
        stock_keys.add((row["point_id"], row["item_type"]))
        for counter in STOCK_COUNTERS:
            if row.get(counter, 0) < 0:
                violations.append(
                    _violation(
                        "NEGATIVE_BALANCE", {**key, "field": counter}, 0, row[counter]
                    )
                )
        total = row["available"] + row["reserved"] + row["delivered"]
        if total != row["donated"]:
            violations.append(
                _violation("POINT_BALANCE_MISMATCH", key, row["donated"], total)
            )
        expected = reserved_by.get((row["point_id"], row["item_type"]), 0)
        if row["reserved"] != expected:
            violations.append(
                _violation("RESERVED_MISMATCH", key, expected, row["reserved"])
            )

    need_keys = set()
    for row in needs:
        key = {"shelter_id": row["shelter_id"], "item_type": row["item_type"]}
        need_keys.add((row["shelter_id"], row["item_type"]))
        for counter in NEED_COUNTERS:
            if row.get(counter, 0) < 0:
                violations.append(
                    _violation(
                        "NEGATIVE_BALANCE", {**key, "field": counter}, 0, row[counter]
                    )
                )
        expected = transit_by.get((row["shelter_id"], row["item_type"]), 0)
        if row["in_transit"] != expected:
            violations.append(
                _violation("IN_TRANSIT_MISMATCH", key, expected, row["in_transit"])
            )

    for c in claims:
        if c.get("status") not in ACTIVE:
            continue
        has_stock = (c["point_id"], c["item_type"]) in stock_keys
        has_need = (c["shelter_id"], c["item_type"]) in need_keys
        if not (has_stock and has_need):
            violations.append(
                _violation("ORPHAN_ACTIVE_CLAIM", {"claim_id": c["claim_id"]}, 1, 0)
            )

    violations.sort(key=lambda v: (v.code, sorted(v.keys.items())))
    return InvariantReport(ok=not violations, violations=violations, checked_at=now())
