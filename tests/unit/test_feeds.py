from datetime import UTC, datetime, timedelta

from conftest import (
    POINT,
    REGION,
    SHELTER,
    SHELTER_2,
    VOLUNTEER,
    VOLUNTEER_2,
    put,
)
from fastapi.testclient import TestClient

from app.main import app
from core import feeds
from core.clock import to_iso
from core.config import get_settings, reset_settings

client = TestClient(app)
COORDINATOR = "50000000-0000-4000-8000-000000000001"
T0 = datetime(2026, 12, 19, 10, 0, tzinfo=UTC)


def add_claim(ddb, n, minutes, volunteer=VOLUNTEER, shelter=SHELTER, region=REGION):
    t = to_iso(T0 + timedelta(minutes=minutes))
    put(
        ddb,
        "claims",
        {
            "claim_id": f"40000000-0000-4000-8000-{n:012d}",
            "volunteer_id": volunteer,
            "point_id": POINT,
            "shelter_id": shelter,
            "region_id": region,
            "item_type": "blanket",
            "qty": 1,
            "status": "DELIVERED",
            "created_at": t,
            "updated_at": t,
            "expires_at": t,
            "expiry_enabled": False,
            "capacity_debited": False,
        },
    )


def ids(claims):
    return [int(c.claim_id[-12:]) for c in claims]


def test_volunteer_feed_newest_first_and_limited(seeded):
    for n in range(1, 6):
        add_claim(seeded, n, minutes=n)
    add_claim(seeded, 99, minutes=50, volunteer=VOLUNTEER_2)
    s = get_settings()
    assert ids(feeds.volunteer_feed(seeded, s, VOLUNTEER, 50)) == [5, 4, 3, 2, 1]
    assert ids(feeds.volunteer_feed(seeded, s, VOLUNTEER, 2)) == [5, 4]


def test_shelter_feed_crosses_empty_filtered_pages(seeded, monkeypatch):
    # 30 newer claims for another shelter, then 3 for ours.
    for n in range(1, 4):
        add_claim(seeded, n, minutes=n, shelter=SHELTER)
    for n in range(10, 40):
        add_claim(seeded, n, minutes=n, shelter=SHELTER_2)
    monkeypatch.setattr(feeds, "FILTERED_PAGE_SIZE", 4)  # many empty pages
    result = feeds.shelter_feed(seeded, get_settings(), SHELTER, 50)
    assert ids(result) == [3, 2, 1]
    assert ids(feeds.shelter_feed(seeded, get_settings(), SHELTER, 2)) == [3, 2]


def test_region_feed_isolated(seeded):
    add_claim(seeded, 1, minutes=1)
    add_claim(seeded, 2, minutes=2, region="demo-south")
    assert ids(feeds.region_feed(seeded, get_settings(), REGION, 50)) == [1]


def test_api_feeds_and_access(seeded, monkeypatch):
    add_claim(seeded, 1, minutes=1)
    v = {"X-Role": "volunteer", "X-User-Id": VOLUNTEER}
    own = client.get("/v1/claims", params={"volunteer_id": VOLUNTEER}, headers=v)
    assert own.status_code == 200 and len(own.json()) == 1
    assert "expiry_enabled" not in own.json()[0]

    sh = {"X-Role": "shelter", "X-User-Id": SHELTER}
    assert (
        len(client.get("/v1/claims", params={"shelter_id": SHELTER}, headers=sh).json())
        == 1
    )
    other_shelter = client.get(
        "/v1/claims", params={"shelter_id": SHELTER_2}, headers=sh
    )
    assert other_shelter.status_code == 403

    monkeypatch.setenv("DEMO_COORDINATOR_ID", COORDINATOR)
    reset_settings()
    co = {"X-Role": "coordinator", "X-User-Id": COORDINATOR}
    region = client.get(
        "/v1/claims", params={"region_id": REGION, "limit": 1}, headers=co
    )
    assert region.status_code == 200 and len(region.json()) == 1
