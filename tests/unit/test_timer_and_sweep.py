import json
from datetime import UTC, datetime, timedelta

from botocore.exceptions import ClientError
from conftest import POINT, SHELTER, VOLUNTEER, VOLUNTEER_2, get
from fastapi.testclient import TestClient

from app.main import app
from core import claims as engine
from core import timer
from core.claims import Deps
from core.config import load_settings, reset_settings
from core.expiry import sweep
from handlers import expiry_sweep

ARN = "arn:aws:states:ap-south-1:000000000000:stateMachine:claim-timer"
T0 = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
client = TestClient(app)


class FakeSfn:
    def __init__(self, error=None):
        self.calls = []
        self.error = error

    def start_execution(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error


def cid(n):
    return f"40000000-0000-4000-8000-{n:012d}"


def body(n=1, volunteer=VOLUNTEER, qty=5):
    return {
        "claim_id": cid(n),
        "volunteer_id": volunteer,
        "point_id": POINT,
        "shelter_id": SHELTER,
        "item_type": "blanket",
        "qty": qty,
    }


def with_timer(monkeypatch, fake):
    monkeypatch.setenv("CLAIM_TIMER_ARN", ARN)
    monkeypatch.setenv("CLAIM_TTL_SECONDS", "60")
    reset_settings()
    monkeypatch.setattr(timer, "get_sfn_client", lambda _settings: fake)


def as_v(vid=VOLUNTEER):
    return {"X-Role": "volunteer", "X-User-Id": vid}


# ---------------------------------------------------------------- timer start


def test_new_claim_starts_one_timer(seeded, monkeypatch):
    fake = FakeSfn()
    with_timer(monkeypatch, fake)
    assert client.post("/v1/claims", json=body(), headers=as_v()).status_code == 201
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["stateMachineArn"] == ARN
    assert call["name"] == f"claim-{cid(1)}"
    assert json.loads(call["input"]) == {"claim_id": cid(1), "wait_seconds": 60}

    assert client.post("/v1/claims", json=body(), headers=as_v()).status_code == 200
    assert len(fake.calls) == 1  # replay never starts a second timer


def test_timer_failure_keeps_the_claim(seeded, monkeypatch):
    boom = ClientError(
        {"Error": {"Code": "AccessDeniedException", "Message": "no"}}, "Start"
    )
    with_timer(monkeypatch, FakeSfn(error=boom))
    response = client.post("/v1/claims", json=body(), headers=as_v())
    assert response.status_code == 201
    assert get(seeded, "claims", {"claim_id": cid(1)})["status"] == "CLAIMED"


def test_existing_execution_is_fine(seeded):
    exists = ClientError(
        {"Error": {"Code": "ExecutionAlreadyExists", "Message": "x"}}, "Start"
    )
    settings = load_settings(
        {"EMBER_ENV": "test", "AWS_REGION": "x", "CLAIM_TIMER_ARN": ARN}
    )
    claim = {
        "claim_id": cid(1),
        "expiry_enabled": True,
        "created_at": "2026-12-20T10:00:00.000Z",
        "expires_at": "2026-12-20T10:15:00.000Z",
    }
    assert (
        timer.start_claim_timer(FakeSfn(error=exists), settings, claim)
        == "ALREADY_STARTED"
    )
    assert timer.start_claim_timer(FakeSfn(), settings, claim) == "STARTED"


def test_no_timer_without_arn(seeded, monkeypatch):
    fake = FakeSfn()
    monkeypatch.setattr(timer, "get_sfn_client", lambda _settings: fake)
    assert client.post("/v1/claims", json=body(), headers=as_v()).status_code == 201
    assert fake.calls == []


# ---------------------------------------------------------------- sweep


def expiring_settings():
    return load_settings(
        {
            "EMBER_ENV": "test",
            "AWS_REGION": "ap-south-1",
            "CLAIM_TIMER_ARN": ARN,
            "CLAIM_TTL_SECONDS": "60",
        }
    )


def make(ddb, n, settings, at, volunteer=VOLUNTEER, qty=2):
    req = body(n, volunteer=volunteer, qty=qty)
    engine.create_claim(ddb, settings, req, volunteer, Deps(now=lambda: at))


def test_sweep_releases_only_overdue_expiry_claims(seeded):
    s = expiring_settings()
    legacy = load_settings({"EMBER_ENV": "test", "AWS_REGION": "ap-south-1"})
    make(seeded, 1, s, T0)  # due
    make(seeded, 2, s, T0 + timedelta(seconds=10), volunteer=VOLUNTEER_2)  # due
    make(seeded, 3, s, T0 + timedelta(minutes=5))  # not due yet
    make(seeded, 4, legacy, T0)  # expiry disabled: never released
    make(seeded, 5, s, T0)  # picked up: never released
    engine.pickup_claim(seeded, s, cid(5), VOLUNTEER, Deps(now=lambda: T0))

    now = T0 + timedelta(minutes=2)
    assert sweep(seeded, s, now=lambda: now) == {"checked": 2, "released": 2}
    statuses = {
        n: get(seeded, "claims", {"claim_id": cid(n)})["status"] for n in range(1, 6)
    }
    assert statuses == {
        1: "EXPIRED",
        2: "EXPIRED",
        3: "CLAIMED",
        4: "CLAIMED",
        5: "PICKED_UP",
    }
    stock = get(seeded, "stock", {"point_id": POINT, "item_type": "blanket"})
    assert (stock["available"], stock["reserved"]) == (14, 6)  # 3 x 2 still held

    # Running again changes nothing.
    assert sweep(seeded, s, now=lambda: now) == {"checked": 0, "released": 0}


def test_sweep_is_bounded(seeded):
    s = expiring_settings()
    for n in range(1, 4):
        make(seeded, n, s, T0, qty=1)
    result = sweep(seeded, s, now=lambda: T0 + timedelta(minutes=5), max_releases=2)
    assert result == {"checked": 2, "released": 2}
    oldest_first = [
        get(seeded, "claims", {"claim_id": cid(n)})["status"] for n in (1, 2, 3)
    ]
    assert oldest_first.count("EXPIRED") == 2


def test_sweep_handler_runs(seeded):
    assert expiry_sweep.handler({}, None) == {"checked": 0, "released": 0}
