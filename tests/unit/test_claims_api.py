from conftest import POINT, SHELTER, VOLUNTEER, VOLUNTEER_2
from fastapi.testclient import TestClient

from app.main import app
from handlers.claim_release import handler

client = TestClient(app)
CLAIM = "40000000-0000-4000-8000-000000000001"
BODY = {
    "claim_id": CLAIM,
    "volunteer_id": VOLUNTEER,
    "point_id": POINT,
    "shelter_id": SHELTER,
    "item_type": "blanket",
    "qty": 10,
}
PUBLIC_FIELDS = {
    "claim_id",
    "volunteer_id",
    "point_id",
    "shelter_id",
    "region_id",
    "item_type",
    "qty",
    "status",
    "created_at",
    "expires_at",
    "updated_at",
    "qty_reported",
    "qty_received",
}


def as_v(vid=VOLUNTEER):
    return {"X-Role": "volunteer", "X-User-Id": vid}


def test_smoke_flow_201_replay_200_shortage_409(seeded):
    first = client.post("/v1/claims", json=BODY, headers=as_v())
    assert first.status_code == 201
    assert set(first.json()) == PUBLIC_FIELDS  # no internal flags leak
    assert first.json()["qty_reported"] is None

    replay = client.post("/v1/claims", json=BODY, headers=as_v())
    assert replay.status_code == 200
    assert replay.json() == first.json()

    other = {
        **BODY,
        "claim_id": "40000000-0000-4000-8000-000000000002",
        "volunteer_id": VOLUNTEER_2,
    }
    shortage = client.post("/v1/claims", json=other, headers=as_v(VOLUNTEER_2))
    assert shortage.status_code == 409
    assert shortage.json()["error"]["code"] == "NEED_ALREADY_COVERED"

    assert (
        client.post(f"/v1/claims/{CLAIM}/pickup", headers=as_v()).json()["status"]
        == "PICKED_UP"
    )
    delivered = client.post(
        f"/v1/claims/{CLAIM}/deliver", json={"qty_reported": 10}, headers=as_v()
    )
    assert delivered.status_code == 200
    assert delivered.json()["qty_reported"] == 10

    again = client.post(
        f"/v1/claims/{CLAIM}/deliver", json={"qty_reported": 10}, headers=as_v()
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "INVALID_STATE"


def test_changed_payload_same_id_409(seeded):
    client.post("/v1/claims", json=BODY, headers=as_v())
    changed = client.post("/v1/claims", json={**BODY, "qty": 5}, headers=as_v())
    assert changed.status_code == 409
    assert changed.json()["error"]["details"] == {"reason": "CLAIM_ID_REUSED"}


def test_other_volunteer_cannot_touch_claim(seeded):
    client.post("/v1/claims", json=BODY, headers=as_v())
    assert (
        client.post(f"/v1/claims/{CLAIM}/cancel", headers=as_v(VOLUNTEER_2)).status_code
        == 403
    )


def test_deliver_mismatch_409(seeded):
    client.post("/v1/claims", json=BODY, headers=as_v())
    client.post(f"/v1/claims/{CLAIM}/pickup", headers=as_v())
    response = client.post(
        f"/v1/claims/{CLAIM}/deliver", json={"qty_reported": 9}, headers=as_v()
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "QTY_MISMATCH"


def test_release_handler(seeded):
    client.post("/v1/claims", json=BODY, headers=as_v())
    assert handler({"claim_id": CLAIM}) == {
        "claim_id": CLAIM,
        "outcome": "NOOP_EXPIRY_DISABLED",
    }


def test_release_handler_rejects_bad_input(seeded):
    import pytest

    with pytest.raises(ValueError):
        handler({"claim_id": "nope"})
    with pytest.raises(ValueError):
        handler("not a dict")
