import pytest
from conftest import POINT, SHELTER, SHELTER_2, get
from fastapi.testclient import TestClient

from app.main import app
from core import db
from core.config import get_settings
from core.errors import NeedBelowZero, NotFound
from core.needs import adjust_need

NOW = "2026-12-19T10:00:00.000Z"


def adjust(client, delta, urgency=None, shelter_id=SHELTER, item="blanket"):
    row, _region = adjust_need(
        client,
        get_settings(),
        shelter_id,
        item,
        delta,
        urgency,
        now=lambda: NOW,
        make_id=lambda: "change-1",
    )
    return row


def need(client, shelter_id=SHELTER, item="blanket"):
    return get(client, "needs", {"shelter_id": shelter_id, "item_type": item})


def test_positive_delta_increases_need_only(seeded):
    row = adjust(seeded, 5)
    assert row["need_remaining"] == 15
    assert (row["in_transit"], row["delivered"], row["urgency"]) == (0, 0, 3)
    assert (row["change_kind"], row["change_id"], row["updated_at"]) == (
        "SHELTER_EDIT",
        "change-1",
        NOW,
    )


def test_negative_delta_within_bounds(seeded):
    assert adjust(seeded, -10)["need_remaining"] == 0


def test_below_zero_rejected_and_unchanged(seeded):
    before = need(seeded)
    with pytest.raises(NeedBelowZero) as err:
        adjust(seeded, -11)
    assert err.value.details == {"need_remaining": 10, "delta": -11}
    assert need(seeded) == before


def test_urgency_only_edit(seeded):
    row = adjust(seeded, 0, urgency=1)
    assert (row["need_remaining"], row["urgency"]) == (10, 1)


def test_urgency_kept_when_not_supplied(seeded):
    adjust(seeded, 2)
    assert need(seeded)["urgency"] == 3


def test_in_transit_never_touched(seeded):
    row = need(seeded)
    seeded.put_item(
        TableName="ember-test-needs", Item=db.to_item({**row, "in_transit": 4})
    )
    adjust(seeded, -3)
    assert need(seeded)["in_transit"] == 4


@pytest.mark.parametrize(
    "shelter_id,item",
    [
        ("20000000-0000-4000-8000-0000000000ff", "blanket"),
        (POINT, "blanket"),
        (SHELTER, "stove"),
    ],
)
def test_bad_references_404(seeded, shelter_id, item):
    with pytest.raises(NotFound):
        adjust(seeded, 1, shelter_id=shelter_id, item=item)


def test_no_upsert_when_row_missing(seeded):
    seeded.delete_item(
        TableName="ember-test-needs",
        Key={"shelter_id": db.to_value(SHELTER_2), "item_type": db.to_value("jacket")},
    )
    with pytest.raises(NotFound):
        adjust(seeded, 5, shelter_id=SHELTER_2, item="jacket")
    assert need(seeded, SHELTER_2, "jacket") is None


@pytest.mark.parametrize("delta", [True, 1.5])
def test_core_rejects_non_int_delta(seeded, delta):
    with pytest.raises(TypeError):
        adjust(seeded, delta)


def test_core_rejects_zero_without_urgency(seeded):
    with pytest.raises(ValueError):
        adjust(seeded, 0)


# ---------- through the API ----------

client = TestClient(app)


def as_shelter(shelter_id=SHELTER):
    return {"X-Role": "shelter", "X-User-Id": shelter_id}


def test_api_returns_need_with_priority_and_no_private_fields(seeded):
    body = {"shelter_id": SHELTER, "item_type": "blanket", "delta": 2}
    response = client.post("/v1/needs", json=body, headers=as_shelter())
    assert response.status_code == 200
    data = response.json()
    # 12 remaining x urgency 3 x (1 + 2 x 0.5 cold index) = 72
    assert (data["need_remaining"], data["priority"]) == (12, 72.0)
    assert "change_kind" not in data and "change_id" not in data


def test_api_below_zero_is_409(seeded):
    body = {"shelter_id": SHELTER, "item_type": "blanket", "delta": -50}
    response = client.post("/v1/needs", json=body, headers=as_shelter())
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NEED_BELOW_ZERO"
    assert need(seeded)["need_remaining"] == 10


def test_api_other_shelter_403(seeded):
    body = {"shelter_id": SHELTER, "item_type": "blanket", "delta": 2}
    response = client.post("/v1/needs", json=body, headers=as_shelter(SHELTER_2))
    assert response.status_code == 403
    assert need(seeded)["need_remaining"] == 10
