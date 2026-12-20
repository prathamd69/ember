"""Server time as fixed-width ISO-8601 UTC strings, e.g. 2026-12-19T10:00:00.000Z.

Fixed width means plain string comparison sorts correctly (DynamoDB sort keys).
"""

from datetime import UTC, datetime


def to_iso(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ValueError("Timestamps must be timezone-aware.")
    utc = moment.astimezone(UTC)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def utc_now_iso() -> str:
    return to_iso(datetime.now(UTC))
