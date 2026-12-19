from datetime import UTC, datetime, timedelta, timezone

import pytest

from core.clock import to_iso, utc_now_iso
from core.models import TIMESTAMP_PATTERN


def test_fixed_width_utc_z():
    moment = datetime(2026, 12, 19, 10, 0, 0, 5000, tzinfo=UTC)
    assert to_iso(moment) == "2026-12-19T10:00:00.005Z"


def test_converts_other_timezones_to_utc():
    ist = timezone(timedelta(hours=5, minutes=30))
    assert (
        to_iso(datetime(2026, 12, 19, 15, 30, tzinfo=ist)) == "2026-12-19T10:00:00.000Z"
    )


def test_naive_datetime_rejected():
    with pytest.raises(ValueError):
        to_iso(datetime(2026, 12, 19))


def test_now_matches_public_pattern():
    import re

    value = utc_now_iso()
    assert re.match(TIMESTAMP_PATTERN, value)
    assert len(value) == 24
