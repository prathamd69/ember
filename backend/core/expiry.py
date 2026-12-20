"""Recovery sweep: release overdue, expiry-enabled CLAIMED claims.

Covers timers that never started or fired late. Safe to run every minute:
each release re-reads the claim by key and is a no-op if already handled.
Oldest claims are visited first so none are starved.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from core import db
from core.claims import Deps, release_expired_claim
from core.clock import to_iso
from core.config import Settings

DEFAULT_MAX_RELEASES = 200


def sweep(
    client: Any,
    settings: Settings,
    now: Callable[[], datetime] | None = None,
    max_releases: int = DEFAULT_MAX_RELEASES,
) -> dict[str, int]:
    clock = now or (lambda: datetime.now(UTC))
    cutoff = to_iso(clock())
    deps = Deps(now=clock)
    counts = {"checked": 0, "released": 0}

    for region in db.scan_all(client, TableName=settings.table("regions")):
        due = db.query_all(
            client,
            TableName=settings.table("claims"),
            IndexName="by_region",
            KeyConditionExpression="#r = :r",
            FilterExpression="#s = :claimed AND #e = :yes AND #x <= :cutoff",
            ExpressionAttributeNames={
                "#r": "region_id",
                "#s": "status",
                "#e": "expiry_enabled",
                "#x": "expires_at",
            },
            ExpressionAttributeValues={
                ":r": db.to_value(region["region_id"]),
                ":claimed": db.to_value("CLAIMED"),
                ":yes": db.to_value(True),
                ":cutoff": db.to_value(cutoff),
            },
            ScanIndexForward=True,  # oldest first
        )
        for claim in due:
            if counts["released"] >= max_releases:
                return counts
            counts["checked"] += 1
            if (
                release_expired_claim(client, settings, claim["claim_id"], deps)
                == "EXPIRED"
            ):
                counts["released"] += 1
    return counts
