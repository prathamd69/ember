import pytest
from conftest import (
    OTHER_REGION_POINT,
    POINT,
    REGION,
    SHELTER,
    get,
    put,
)
from fastapi.testclient import TestClient

from app.main import app
from core import db
from core.config import get_settings
from core.errors import NotFound
from core.stock import add_donation

NOW = "2026-12-19T10:00:00.000Z"


def donate(client, point_id=POINT, item="blanket", qty=5):
    return add_donation(client, get_settings(), point_id, item, qty, now=lambda: NOW)


def stock(client, point_id=POINT, item="blanket"):
    return get(client, "stock", {"point_id": point_id, "item_type": item})


def test_donation_adds_to_available_and_donated_only(seeded):
    row = donate(seeded, qty=5)
    assert (row["available"], row["donated"]) == (25, 25)
    assert (row["reserved"], row["delivered"]) == (0, 0)
    assert row["updated_at"] == NOW


def test_donations_accumulate(seeded):
    donate(seeded, qty=5)
    donate(seeded, qty=7)
    row = stock(seeded)
    assert (row["available"], row["donated"]) == (32, 32)


def test_balance_equation_holds(seeded):
    donate(seeded, qty=3)
    row = stock(seeded)
    assert row["available"] + row["reserved"] + row["delivered"] == row["donated"]


@pytest.mark.parametrize(
    "point_id,item",
    [
        ("10000000-0000-4000-8000-0000000000ff", "blanket"),  # unknown site
        (SHELTER, "blanket"),  # a shelter, not a point
        (POINT, "stove"),  # item not offered in region
    ],
)
def test_bad_references_are_404_and_change_nothing(seeded, point_id, item):
    before = stock(seeded)
    with pytest.raises(NotFound):
        donate(seeded, point_id=point_id, item=item)
    assert stock(seeded) == before


def test_no_upsert_when_row_missing(seeded):
    seeded.delete_item(
        TableName="ember-test-stock",
        Key={"point_id": db.to_value(POINT), "item_type": db.to_value("jacket")},
    )
    with pytest.raises(NotFound):
        donate(seeded, item="jacket")
    assert stock(seeded, item="jacket") is None


def test_row_in_wrong_region_is_rejected(seeded):
    row = stock(seeded)
    put(seeded, "stock", {**row, "region_id": "demo-south"})
    with pytest.raises(NotFound):
        donate(seeded)
    assert stock(seeded)["available"] == 20


@pytest.mark.parametrize("qty", [0, -1, True, 1.5])
def test_core_rejects_bad_qty(seeded, qty):
    with pytest.raises(ValueError):
        donate(seeded, qty=qty)


# ---------- through the API ----------

client = TestClient(app)


def as_point(point_id=POINT):
    return {"X-Role": "point", "X-User-Id": point_id}


def test_api_donation_201_and_no_donor_stored(seeded):
    body = {"point_id": POINT, "item_type": "blanket", "qty": 4, "donor_name": "Meera"}
    response = client.post("/v1/donations", json=body, headers=as_point())
    assert response.status_code == 201
    data = response.json()
    assert (data["available"], data["donated"], data["region_id"]) == (24, 24, REGION)
    assert "donor_name" not in data
    assert "donor_name" not in stock(seeded)
    assert "Meera" not in str(stock(seeded))


def test_api_other_point_is_403_and_unchanged(seeded):
    body = {"point_id": POINT, "item_type": "blanket", "qty": 4}
    response = client.post(
        "/v1/donations", json=body, headers=as_point(OTHER_REGION_POINT)
    )
    assert response.status_code == 403
    assert stock(seeded)["available"] == 20


def test_api_unknown_item_404_shape(seeded):
    body = {"point_id": POINT, "item_type": "stove", "qty": 1}
    response = client.post("/v1/donations", json=body, headers=as_point())
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
