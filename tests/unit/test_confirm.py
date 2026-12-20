import pytest
from conftest import POINT, SHELTER, SHELTER_2, VOLUNTEER, get
from fastapi.testclient import TestClient

from app.main import app
from core import claims as engine
from core.config import get_settings
from core.errors import Forbidden, InvalidState

CLAIM = "40000000-0000-4000-8000-000000000001"
client = TestClient(app)


def delivered_claim(ddb):
    s = get_settings()
    req = {
        "claim_id": CLAIM,
        "volunteer_id": VOLUNTEER,
        "point_id": POINT,
        "shelter_id": SHELTER,
        "item_type": "blanket",
        "qty": 10,
    }
    engine.create_claim(ddb, s, req, VOLUNTEER)
    engine.pickup_claim(ddb, s, CLAIM, VOLUNTEER)
    engine.deliver_claim(ddb, s, CLAIM, VOLUNTEER, 10)


def counters(ddb):
    stock = get(ddb, "stock", {"point_id": POINT, "item_type": "blanket"})
    need = get(ddb, "needs", {"shelter_id": SHELTER, "item_type": "blanket"})
    return stock["delivered"], need["delivered"], stock["available"]


def test_matching_count_confirms(seeded):
    delivered_claim(seeded)
    row = engine.confirm_claim(seeded, get_settings(), CLAIM, SHELTER, 10)
    assert (row["status"], row["qty_received"]) == ("CONFIRMED", 10)
    assert counters(seeded) == (10, 10, 10)


def test_mismatch_disputes_without_moving_stock(seeded):
    delivered_claim(seeded)
    row = engine.confirm_claim(seeded, get_settings(), CLAIM, SHELTER, 9)
    assert (row["status"], row["qty_received"]) == ("DISPUTED", 9)
    assert counters(seeded) == (10, 10, 10)  # delivered counters stay at 10


def test_repeat_confirmation_is_409(seeded):
    delivered_claim(seeded)
    engine.confirm_claim(seeded, get_settings(), CLAIM, SHELTER, 10)
    with pytest.raises(InvalidState):
        engine.confirm_claim(seeded, get_settings(), CLAIM, SHELTER, 9)
    assert get(seeded, "claims", {"claim_id": CLAIM})["status"] == "CONFIRMED"


def test_confirm_before_delivery_is_409(seeded):
    s = get_settings()
    req = {
        "claim_id": CLAIM,
        "volunteer_id": VOLUNTEER,
        "point_id": POINT,
        "shelter_id": SHELTER,
        "item_type": "blanket",
        "qty": 10,
    }
    engine.create_claim(seeded, s, req, VOLUNTEER)
    with pytest.raises(InvalidState):
        engine.confirm_claim(seeded, s, CLAIM, SHELTER, 10)


def test_only_destination_shelter(seeded):
    delivered_claim(seeded)
    with pytest.raises(Forbidden):
        engine.confirm_claim(seeded, get_settings(), CLAIM, SHELTER_2, 10)


def test_api_confirm_and_roles(seeded):
    delivered_claim(seeded)
    as_volunteer = {"X-Role": "volunteer", "X-User-Id": VOLUNTEER}
    as_shelter = {"X-Role": "shelter", "X-User-Id": SHELTER}
    url = f"/v1/claims/{CLAIM}/confirm"
    assert (
        client.post(url, json={"qty_received": 9}, headers=as_volunteer).status_code
        == 403
    )
    assert (
        client.post(url, json={"qty_received": 0}, headers=as_shelter).status_code
        == 422
    )
    response = client.post(url, json={"qty_received": 9}, headers=as_shelter)
    assert response.status_code == 200
    assert (response.json()["status"], response.json()["qty_received"]) == (
        "DISPUTED",
        9,
    )
