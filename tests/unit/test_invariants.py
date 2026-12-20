import pytest
from conftest import POINT, REGION, SHELTER, VOLUNTEER, get, put
from fastapi.testclient import TestClient

from app.main import app
from core import claims as engine
from core import invariants
from core.config import get_settings, reset_settings

client = TestClient(app)
COORDINATOR = "50000000-0000-4000-8000-000000000001"
CLAIM = "40000000-0000-4000-8000-000000000001"
NOW = "2026-12-19T12:00:00.000Z"


def check(ddb):
    return invariants.check_region(ddb, get_settings(), REGION, now=lambda: NOW)


def make_claim(ddb):
    req = {
        "claim_id": CLAIM,
        "volunteer_id": VOLUNTEER,
        "point_id": POINT,
        "shelter_id": SHELTER,
        "item_type": "blanket",
        "qty": 10,
    }
    engine.create_claim(ddb, get_settings(), req, VOLUNTEER)


def test_seed_is_healthy(seeded):
    report = check(seeded)
    assert (report.ok, report.violations, report.checked_at) == (True, [], NOW)


def test_healthy_after_real_claim(seeded):
    make_claim(seeded)
    assert check(seeded).ok is True


def codes(report):
    return [v.code for v in report.violations]


def test_detects_corrupted_counter(seeded):
    row = get(seeded, "stock", {"point_id": POINT, "item_type": "blanket"})
    put(seeded, "stock", {**row, "available": 21})
    report = check(seeded)
    assert report.ok is False
    assert codes(report) == ["POINT_BALANCE_MISMATCH"]
    v = report.violations[0]
    assert (v.expected, v.actual, v.keys) == (
        20,
        21,
        {"point_id": POINT, "item_type": "blanket"},
    )


def test_detects_reserved_without_claim(seeded):
    row = get(seeded, "stock", {"point_id": POINT, "item_type": "blanket"})
    put(seeded, "stock", {**row, "available": 15, "reserved": 5})
    assert codes(check(seeded)) == ["RESERVED_MISMATCH"]


def test_detects_in_transit_drift_and_negative(seeded):
    make_claim(seeded)
    row = get(seeded, "needs", {"shelter_id": SHELTER, "item_type": "blanket"})
    put(seeded, "needs", {**row, "in_transit": -1})
    assert codes(check(seeded)) == ["IN_TRANSIT_MISMATCH", "NEGATIVE_BALANCE"]


def test_detects_orphan_active_claim(seeded):
    make_claim(seeded)
    seeded.delete_item(
        TableName="ember-test-needs",
        Key={"shelter_id": {"S": SHELTER}, "item_type": {"S": "blanket"}},
    )
    assert "ORPHAN_ACTIVE_CLAIM" in codes(check(seeded))


def test_read_failure_is_an_error_not_green(seeded):
    def broken(**_kwargs):
        raise RuntimeError("read failed")

    seeded.scan = broken
    with pytest.raises(RuntimeError):
        check(seeded)


def test_api_returns_report(seeded, monkeypatch):
    monkeypatch.setenv("DEMO_COORDINATOR_ID", COORDINATOR)
    reset_settings()
    headers = {"X-Role": "coordinator", "X-User-Id": COORDINATOR}
    response = client.get(
        "/v1/health/invariant", params={"region_id": REGION}, headers=headers
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
