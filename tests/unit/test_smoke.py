"""Offline smoke flow through HTTP on the devtools demo seed (spec section 9)."""

import pytest
from conftest import table_name
from fastapi.testclient import TestClient

from app.main import app
from core.config import reset_settings
from devtools import seed

client = TestClient(app)
CLAIM_1 = "40000000-0000-4000-8000-000000000001"
CLAIM_2 = "40000000-0000-4000-8000-000000000002"


@pytest.fixture
def demo(ddb, monkeypatch):
    seed.seed_demo(ddb, table_name)
    monkeypatch.setenv("DEMO_COORDINATOR_ID", seed.COORDINATOR_ID)
    reset_settings()
    return ddb


def h(role, uid):
    return {"X-Role": role, "X-User-Id": uid}


def test_end_to_end(demo):
    vol = h("volunteer", seed.VOLUNTEER_ID)
    coord = h("coordinator", seed.COORDINATOR_ID)

    assert [r["region_id"] for r in client.get("/v1/regions").json()] == [
        seed.REGION_ID
    ]
    assert (
        len(client.get("/v1/volunteers", params={"region_id": seed.REGION_ID}).json())
        == 2
    )

    body = {
        "claim_id": CLAIM_1,
        "volunteer_id": seed.VOLUNTEER_ID,
        "point_id": seed.POINT_ID,
        "shelter_id": seed.SHELTER_ID,
        "item_type": "blanket",
        "qty": 10,
    }
    assert client.post("/v1/claims", json=body, headers=vol).status_code == 201
    assert client.post("/v1/claims", json=body, headers=vol).status_code == 200
    shortage = client.post(
        "/v1/claims", json={**body, "claim_id": CLAIM_2}, headers=vol
    )
    assert shortage.status_code == 409

    assert client.post(f"/v1/claims/{CLAIM_1}/pickup", headers=vol).status_code == 200
    delivered = client.post(
        f"/v1/claims/{CLAIM_1}/deliver", json={"qty_reported": 10}, headers=vol
    )
    assert delivered.json()["status"] == "DELIVERED"

    board = client.get(
        "/v1/board", params={"region_id": seed.REGION_ID}, headers=vol
    ).json()
    stock = next(r for r in board["stock"] if r["item_type"] == "blanket")
    need = next(n for n in board["needs"] if n["item_type"] == "blanket")
    assert (stock["available"], stock["reserved"], stock["delivered"]) == (10, 0, 10)
    assert (need["need_remaining"], need["in_transit"], need["delivered"]) == (0, 0, 10)

    feed = client.get(
        "/v1/claims", params={"region_id": seed.REGION_ID}, headers=coord
    ).json()
    assert [c["claim_id"] for c in feed] == [CLAIM_1]

    health = client.get(
        "/v1/health/invariant", params={"region_id": seed.REGION_ID}, headers=coord
    ).json()
    assert health == {"ok": True, "violations": [], "checked_at": health["checked_at"]}

    donation = {"point_id": seed.POINT_ID, "item_type": "blanket", "qty": 5}
    assert (
        client.post(
            "/v1/donations", json=donation, headers=h("point", seed.POINT_ID)
        ).status_code
        == 201
    )
    need_up = {"shelter_id": seed.SHELTER_ID, "item_type": "blanket", "delta": 5}
    assert (
        client.post(
            "/v1/needs", json=need_up, headers=h("shelter", seed.SHELTER_ID)
        ).json()["need_remaining"]
        == 5
    )
