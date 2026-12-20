from conftest import (
    OTHER_REGION,
    POINT,
    REGION,
    SHELTER,
    VOLUNTEER,
    get,
    put,
)
from fastapi.testclient import TestClient

from app.main import app
from core import board
from core.config import get_settings

client = TestClient(app)
AS_VOLUNTEER = {"X-Role": "volunteer", "X-User-Id": VOLUNTEER}


def test_regions_nested_center_and_sorted(seeded):
    response = client.get("/v1/regions")
    assert response.status_code == 200
    regions = response.json()
    assert [r["region_id"] for r in regions] == [REGION, OTHER_REGION]
    north = regions[0]
    assert north["center"] == {"lat": 28.61, "lon": 77.21}
    assert north["item_types"] == ["blanket", "jacket"]
    assert north["cold_index"] == 0.5
    assert north["cold_index_updated_at"] is None
    assert "claim_ttl_seconds" not in north


def test_regions_paginate(seeded):
    for i in range(12):
        row = {
            **get(seeded, "regions", {"region_id": REGION}),
            "region_id": f"extra-{i:02d}",
        }
        put(seeded, "regions", row)
    settings = get_settings()
    # Force tiny scan pages to prove pagination is followed.
    original = seeded.scan

    def small_pages(**kwargs):
        return original(**{**kwargs, "Limit": 3})

    seeded.scan = small_pages
    try:
        assert len(board.list_regions(seeded, settings)) == 14
    finally:
        seeded.scan = original


def test_volunteers_public_fields_only(seeded):
    response = client.get("/v1/volunteers", params={"region_id": REGION})
    assert response.status_code == 200
    vols = response.json()
    assert [v["name"] for v in vols] == ["Asha", "Ravi"]
    assert set(vols[0]) == {"volunteer_id", "name", "vehicle_capacity"}


def test_volunteers_unknown_region_404(seeded):
    assert (
        client.get("/v1/volunteers", params={"region_id": "nowhere"}).status_code == 404
    )


def test_board_region_isolation_privacy_and_priority(seeded):
    response = client.get(
        "/v1/board", params={"region_id": REGION}, headers=AS_VOLUNTEER
    )
    assert response.status_code == 200
    data = response.json()
    assert data["region"]["region_id"] == REGION
    assert data["cold_index"] == 0.5
    assert {s["region_id"] for s in data["sites"]} == {REGION}
    assert len(data["sites"]) == 4
    assert all("contact" not in s for s in data["sites"])
    assert {r["region_id"] for r in data["stock"] + data["needs"]} == {REGION}
    top = data["needs"][0]
    # 10 remaining x urgency 3 x (1 + 2 x 0.5) = 60
    assert (top["shelter_id"], top["item_type"], top["priority"]) == (
        SHELTER,
        "blanket",
        60.0,
    )
    assert all("change_kind" not in n for n in data["needs"])
    assert data["as_of"].endswith("Z")


def test_board_counts_are_ints(seeded):
    data = client.get(
        "/v1/board", params={"region_id": REGION}, headers=AS_VOLUNTEER
    ).json()
    row = next(
        r
        for r in data["stock"]
        if r["point_id"] == POINT and r["item_type"] == "blanket"
    )
    assert row["available"] == 20 and isinstance(row["available"], int)


def test_board_unknown_region_404(seeded):
    response = client.get(
        "/v1/board", params={"region_id": "nowhere"}, headers=AS_VOLUNTEER
    )
    assert response.status_code == 404
