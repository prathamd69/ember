from datetime import UTC, datetime

from conftest import (
    POINT,
    REGION,
    SHELTER,
    SHELTER_2,
    VOLUNTEER,
    VOLUNTEER_2,
    get,
    put,
)
from fastapi.testclient import TestClient

from app.main import app
from core import claims as engine
from core import suggest
from core.config import get_settings

client = TestClient(app)
MISSING = "30000000-0000-4000-8000-0000000000ff"


def ask(volunteer_id=VOLUNTEER, lat=28.6, lon=77.2):
    return client.get(
        "/v1/runs/suggest",
        params={"volunteer_id": volunteer_id, "lat": lat, "lon": lon},
        headers={"X-Role": "volunteer", "X-User-Id": volunteer_id},
    )


def balances(ddb):
    stock = get(ddb, "stock", {"point_id": POINT, "item_type": "blanket"})
    need = get(ddb, "needs", {"shelter_id": SHELTER, "item_type": "blanket"})
    return stock, need


def test_seeded_board_suggests_one_leg(seeded):
    response = ask()
    assert response.status_code == 200
    stops = response.json()["stops"]
    assert len(stops) == 1
    stop = stops[0]
    assert (stop["point"]["site_id"], stop["shelter"]["site_id"]) == (POINT, SHELTER)
    assert (stop["item_type"], stop["qty"]) == ("blanket", 10)
    assert stop["km"] >= 0
    assert "contact" not in stop["point"] and "contact" not in stop["shelter"]


def test_suggestion_is_read_only(seeded):
    before = balances(seeded)
    ask()
    assert balances(seeded) == before
    feed = client.get(
        "/v1/claims",
        params={"volunteer_id": VOLUNTEER},
        headers={"X-Role": "volunteer", "X-User-Id": VOLUNTEER},
    )
    assert feed.json() == []


def test_active_claims_reduce_capacity(seeded):
    put(
        seeded,
        "needs",
        {
            **get(seeded, "needs", {"shelter_id": SHELTER_2, "item_type": "blanket"}),
            "need_remaining": 30,
            "urgency": 2,
        },
    )
    engine.create_claim(
        seeded,
        get_settings(),
        {
            "claim_id": "40000000-0000-4000-8000-000000000001",
            "volunteer_id": VOLUNTEER,
            "point_id": POINT,
            "shelter_id": SHELTER,
            "item_type": "blanket",
            "qty": 6,
        },
        VOLUNTEER,
    )
    # capacity 20 - 6 active = 14; stock left 14; needs 4 and 30 left
    stops = ask().json()["stops"]
    assert sum(s["qty"] for s in stops) == 14
    assert stops[0]["shelter"]["site_id"] == SHELTER_2
    # the other volunteer has their full 20, but only 14 stock remains
    other = ask(VOLUNTEER_2).json()["stops"]
    assert sum(s["qty"] for s in other) == 14


def test_full_vehicle_gets_empty_list(seeded):
    row = get(seeded, "volunteers", {"volunteer_id": VOLUNTEER})
    put(seeded, "volunteers", {**row, "vehicle_capacity": 6})
    engine.create_claim(
        seeded,
        get_settings(),
        {
            "claim_id": "40000000-0000-4000-8000-000000000002",
            "volunteer_id": VOLUNTEER,
            "point_id": POINT,
            "shelter_id": SHELTER,
            "item_type": "blanket",
            "qty": 6,
        },
        VOLUNTEER,
    )
    response = ask()
    assert (response.status_code, response.json()) == (200, {"stops": []})


def test_nothing_needed_is_an_empty_list(seeded):
    row = get(seeded, "needs", {"shelter_id": SHELTER, "item_type": "blanket"})
    put(seeded, "needs", {**row, "need_remaining": 0})
    assert ask().json() == {"stops": []}


def test_unknown_volunteer_is_404(seeded):
    response = ask(MISSING)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_other_volunteer_and_bad_coords_rejected(seeded):
    response = client.get(
        "/v1/runs/suggest",
        params={"volunteer_id": VOLUNTEER_2, "lat": 28.6, "lon": 77.2},
        headers={"X-Role": "volunteer", "X-User-Id": VOLUNTEER},
    )
    assert response.status_code == 403
    assert ask(lat=91).status_code == 422
    assert ask(lon=-181).status_code == 422
    shelter = client.get(
        "/v1/runs/suggest",
        params={"volunteer_id": VOLUNTEER, "lat": 28.6, "lon": 77.2},
        headers={"X-Role": "shelter", "X-User-Id": SHELTER},
    )
    assert shelter.status_code == 403


def test_fresh_severe_cold_switches_mode(seeded):
    region = get(seeded, "regions", {"region_id": REGION})
    put(
        seeded,
        "regions",
        {
            **region,
            "cold_index": 0.9,
            "cold_index_updated_at": "2026-12-20T05:30:00.000Z",
        },
    )
    seen = []
    real = suggest.plan_run

    def spy(**kwargs):
        seen.append(kwargs["severe"])
        return real(**kwargs)

    s = get_settings()
    fixed = lambda: datetime(2026, 12, 20, 6, 0, tzinfo=UTC)
    original = suggest.plan_run
    suggest.plan_run = spy
    try:
        suggest.suggest_run(seeded, s, VOLUNTEER, 28.6, 77.2, now=fixed)
        late = lambda: datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
        suggest.suggest_run(seeded, s, VOLUNTEER, 28.6, 77.2, now=late)
    finally:
        suggest.plan_run = original
    assert seen == [True, False]  # stale weather falls back to normal mode
