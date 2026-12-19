"""Claim engine tests against moto, following the spec's section 8 fixture.

Seed: point holds 20 blankets, shelter needs 10 (urgency 3), two volunteers.
"""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from botocore.exceptions import ClientError, ReadTimeoutError
from conftest import (
    OTHER_REGION_SHELTER,
    POINT,
    POINT_2,
    SHELTER,
    SHELTER_2,
    VOLUNTEER,
    VOLUNTEER_2,
    get,
    put,
)

from core import claims as engine
from core.claims import Deps
from core.config import get_settings, load_settings
from core.errors import (
    ConfigError,
    Forbidden,
    InsufficientStock,
    InvalidState,
    NeedAlreadyCovered,
    NotFound,
    QtyMismatch,
    RetryLater,
)

T0 = datetime(2026, 12, 19, 10, 0, tzinfo=UTC)


def cid(n: int) -> str:
    return f"40000000-0000-4000-8000-{n:012d}"


def request(
    n=1, volunteer=VOLUNTEER, qty=10, point=POINT, shelter=SHELTER, item="blanket"
):
    return {
        "claim_id": cid(n),
        "volunteer_id": volunteer,
        "point_id": point,
        "shelter_id": shelter,
        "item_type": item,
        "qty": qty,
    }


class FakeClock:
    def __init__(self, start=T0):
        self.t = start

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += timedelta(seconds=seconds)


def deps(clock=None) -> Deps:
    return Deps(now=clock or FakeClock(), sleep=lambda _s: None, rand=lambda: 0.5)


def create(client, req, actor=None, settings=None, d=None):
    return engine.create_claim(
        client,
        settings or get_settings(),
        req,
        actor or req["volunteer_id"],
        d or deps(),
    )


def balances(client, point=POINT, shelter=SHELTER, item="blanket"):
    s = get(client, "stock", {"point_id": point, "item_type": item})
    n = get(client, "needs", {"shelter_id": shelter, "item_type": item})
    return {
        "available": s["available"],
        "reserved": s["reserved"],
        "point_delivered": s["delivered"],
        "need_remaining": n["need_remaining"],
        "in_transit": n["in_transit"],
        "shelter_delivered": n["delivered"],
    }


SEED = {
    "available": 20,
    "reserved": 0,
    "point_delivered": 0,
    "need_remaining": 10,
    "in_transit": 0,
    "shelter_delivered": 0,
}


class Serialized:
    """Make each moto call atomic, like a real DynamoDB request.

    moto is not thread-safe: without this, two threads can interleave inside
    one fake transaction and both "win". Real DynamoDB evaluates conditions
    atomically. Threads still interleave BETWEEN calls (validation reads,
    reconcile reads, writes), which is the race our engine must handle.
    """

    def __init__(self, real):
        self._real = real
        self._lock = threading.Lock()

    def __getattr__(self, name):
        method = getattr(self._real, name)

        def locked(*args, **kwargs):
            with self._lock:
                return method(*args, **kwargs)

        return locked


# ------------------------------------------------------------ create


def test_create_reserves_atomically(seeded):
    claim, created = create(seeded, request())
    assert created is True
    assert claim["status"] == "CLAIMED"
    assert claim["region_id"] == "demo-north"
    assert claim["created_at"] == "2026-12-19T10:00:00.000Z"
    assert claim["expires_at"] == "2026-12-19T10:15:00.000Z"  # region ttl 900s
    assert claim["expiry_enabled"] is False
    assert balances(seeded) == {
        **SEED,
        "available": 10,
        "reserved": 10,
        "need_remaining": 0,
        "in_transit": 10,
    }
    need = get(seeded, "needs", {"shelter_id": SHELTER, "item_type": "blanket"})
    assert need["change_kind"] == "CLAIM"


def test_second_claim_loses_with_need_covered(seeded):
    create(seeded, request(1))
    with pytest.raises(NeedAlreadyCovered):
        create(seeded, request(2, volunteer=VOLUNTEER_2))
    assert balances(seeded)["available"] == 10
    assert get(seeded, "claims", {"claim_id": cid(2)}) is None


def test_stock_shortage_takes_precedence(seeded):
    with pytest.raises(InsufficientStock) as err:
        create(seeded, request(qty=25))
    assert err.value.details == {"available": 20}
    assert balances(seeded) == SEED


def test_parallel_race_one_winner(seeded):
    reqs = [
        request(n, volunteer=VOLUNTEER if n % 2 else VOLUNTEER_2) for n in range(1, 11)
    ]

    fake_db = Serialized(seeded)

    def attempt(req):
        try:
            create(fake_db, req)
            return "201"
        except NeedAlreadyCovered:
            return "409"

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(attempt, reqs))
    assert results.count("201") == 1
    assert results.count("409") == 9
    assert balances(seeded) == {
        **SEED,
        "available": 10,
        "reserved": 10,
        "need_remaining": 0,
        "in_transit": 10,
    }


def test_two_points_compete_for_one_need(seeded):
    put(
        seeded,
        "stock",
        {
            **get(seeded, "stock", {"point_id": POINT_2, "item_type": "blanket"}),
            "available": 20,
            "donated": 20,
        },
    )
    create(seeded, request(1, point=POINT))
    with pytest.raises(NeedAlreadyCovered):
        create(seeded, request(2, volunteer=VOLUNTEER_2, point=POINT_2))
    assert (
        get(seeded, "stock", {"point_id": POINT_2, "item_type": "blanket"})["available"]
        == 20
    )


def test_two_shelters_compete_for_one_stock(seeded):
    put(
        seeded,
        "needs",
        {
            **get(seeded, "needs", {"shelter_id": SHELTER_2, "item_type": "blanket"}),
            "need_remaining": 20,
        },
    )
    create(seeded, request(1, qty=15, shelter=SHELTER_2))
    with pytest.raises(InsufficientStock):
        create(seeded, request(2, volunteer=VOLUNTEER_2, qty=10, shelter=SHELTER))
    assert balances(seeded)["need_remaining"] == 10


# ------------------------------------------------------------ replay


def test_replay_returns_stored_claim_even_after_depletion(seeded):
    first, _ = create(seeded, request())
    again, created = create(
        seeded, request(), d=deps(FakeClock(T0 + timedelta(minutes=3)))
    )
    assert created is False
    assert again == first
    assert balances(seeded)["available"] == 10  # no second reservation


def test_replay_returns_current_status(seeded):
    create(seeded, request())
    engine.cancel_claim(seeded, get_settings(), cid(1), VOLUNTEER, deps())
    again, created = create(seeded, request())
    assert (again["status"], created) == ("CANCELLED", False)
    assert balances(seeded) == SEED  # not reopened


def test_reused_id_with_changed_payload_rejected(seeded):
    create(seeded, request(qty=5))
    with pytest.raises(InvalidState) as err:
        create(seeded, request(qty=6))
    assert err.value.details == {"reason": "CLAIM_ID_REUSED"}


def test_reused_id_by_other_volunteer_forbidden(seeded):
    create(seeded, request())
    with pytest.raises(Forbidden):
        create(seeded, request(volunteer=VOLUNTEER_2))


# ------------------------------------------------------------ validation


@pytest.mark.parametrize(
    "overrides,error",
    [
        ({"point_id": SHELTER}, NotFound),
        ({"shelter_id": POINT}, NotFound),
        ({"shelter_id": OTHER_REGION_SHELTER}, NotFound),
        ({"item_type": "stove"}, NotFound),
        ({"volunteer_id": "30000000-0000-4000-8000-0000000000ff"}, NotFound),
    ],
)
def test_bad_references_change_nothing(seeded, overrides, error):
    req = {**request(), **overrides}
    with pytest.raises(error):
        create(seeded, req, actor=req["volunteer_id"])
    assert balances(seeded) == SEED
    assert get(seeded, "claims", {"claim_id": cid(1)}) is None


def test_actor_must_be_the_volunteer(seeded):
    with pytest.raises(Forbidden):
        create(seeded, request(), actor=VOLUNTEER_2)


def test_missing_balance_row_is_404_not_shortage(seeded):
    seeded.delete_item(
        TableName="ember-test-stock",
        Key={"point_id": {"S": POINT}, "item_type": {"S": "jacket"}},
    )
    with pytest.raises(NotFound):
        create(seeded, request(item="jacket", qty=1))
    assert get(seeded, "stock", {"point_id": POINT, "item_type": "jacket"}) is None


def test_strict_capacity_refused(seeded):
    settings = load_settings(
        {"EMBER_ENV": "test", "AWS_REGION": "ap-south-1", "STRICT_CAPACITY": "true"}
    )
    with pytest.raises(ConfigError):
        create(seeded, request(), settings=settings)


# ------------------------------------------------------------ retries


class Flaky:
    """Wraps the moto client; injects failures into transact_write_items."""

    def __init__(self, real, failures):
        self.real = real
        self.failures = list(failures)
        self.calls = 0

    def __getattr__(self, name):
        return getattr(self.real, name)

    def transact_write_items(self, **kwargs):
        self.calls += 1
        if self.failures:
            mode = self.failures.pop(0)
            if mode == "commit_then_timeout":
                self.real.transact_write_items(**kwargs)
                raise ReadTimeoutError(endpoint_url="https://dynamodb")
            raise mode
        return self.real.transact_write_items(**kwargs)


def conflict():
    return ClientError(
        {
            "Error": {"Code": "TransactionCanceledException", "Message": "conflict"},
            "CancellationReasons": [
                {"Code": "TransactionConflict"},
                {"Code": "None"},
                {"Code": "None"},
            ],
        },
        "TransactWriteItems",
    )


def throttled():
    return ClientError(
        {"Error": {"Code": "ThrottlingException", "Message": "slow down"}},
        "TransactWriteItems",
    )


def test_conflict_then_success(seeded):
    flaky = Flaky(seeded, [conflict()])
    d = deps()
    _claim, created = create(flaky, request(), d=d)
    assert created is True and flaky.calls == 2
    assert len(d.sleeps) == 1
    assert balances(seeded)["reserved"] == 10


def test_exhausted_retries_report_retry_later_and_change_nothing(seeded):
    flaky = Flaky(seeded, [conflict(), throttled(), conflict()])
    d = deps()
    with pytest.raises(RetryLater):
        create(flaky, request(), d=d)
    assert flaky.calls == 3 and len(d.sleeps) == 2
    assert balances(seeded) == SEED


def test_unknown_outcome_after_commit_is_reconciled(seeded):
    flaky = Flaky(seeded, ["commit_then_timeout"])
    _claim, created = create(flaky, request())
    assert created is True and flaky.calls == 1
    assert balances(seeded)["reserved"] == 10  # reserved exactly once


def test_unexpected_error_is_not_retried(seeded):
    boom = ClientError(
        {"Error": {"Code": "ValidationException", "Message": "bad"}},
        "TransactWriteItems",
    )
    flaky = Flaky(seeded, [boom])
    with pytest.raises(ClientError):
        create(flaky, request())
    assert flaky.calls == 1


# ------------------------------------------------------------ transitions


def test_full_happy_path(seeded):
    create(seeded, request())
    s = get_settings()
    assert (
        engine.pickup_claim(seeded, s, cid(1), VOLUNTEER, deps())["status"]
        == "PICKED_UP"
    )
    assert balances(seeded)["reserved"] == 10  # pickup moves nothing
    done = engine.deliver_claim(seeded, s, cid(1), VOLUNTEER, 10, deps())
    assert (done["status"], done["qty_reported"]) == ("DELIVERED", 10)
    assert balances(seeded) == {
        "available": 10,
        "reserved": 0,
        "point_delivered": 10,
        "need_remaining": 0,
        "in_transit": 0,
        "shelter_delivered": 10,
    }
    with pytest.raises(InvalidState):  # repeated delivery changes nothing
        engine.deliver_claim(seeded, s, cid(1), VOLUNTEER, 10, deps())
    assert balances(seeded)["point_delivered"] == 10


def test_cancel_restores_seed_and_retry_is_409(seeded):
    create(seeded, request())
    s = get_settings()
    assert (
        engine.cancel_claim(seeded, s, cid(1), VOLUNTEER, deps())["status"]
        == "CANCELLED"
    )
    assert balances(seeded) == SEED
    with pytest.raises(InvalidState):
        engine.cancel_claim(seeded, s, cid(1), VOLUNTEER, deps())
    assert balances(seeded) == SEED
    need = get(seeded, "needs", {"shelter_id": SHELTER, "item_type": "blanket"})
    assert need["change_kind"] == "CANCEL"


@pytest.mark.parametrize(
    "action",
    [
        lambda c, s: engine.deliver_claim(
            c, s, cid(1), VOLUNTEER, 10, deps()
        ),  # before pickup
    ],
)
def test_deliver_before_pickup_rejected(seeded, action):
    create(seeded, request())
    with pytest.raises(InvalidState):
        action(seeded, get_settings())
    assert balances(seeded)["reserved"] == 10


def test_cancel_after_pickup_rejected(seeded):
    create(seeded, request())
    s = get_settings()
    engine.pickup_claim(seeded, s, cid(1), VOLUNTEER, deps())
    with pytest.raises(InvalidState):
        engine.cancel_claim(seeded, s, cid(1), VOLUNTEER, deps())


def test_partial_report_rejected_without_movement(seeded):
    create(seeded, request())
    s = get_settings()
    engine.pickup_claim(seeded, s, cid(1), VOLUNTEER, deps())
    with pytest.raises(QtyMismatch):
        engine.deliver_claim(seeded, s, cid(1), VOLUNTEER, 9, deps())
    assert get(seeded, "claims", {"claim_id": cid(1)})["status"] == "PICKED_UP"
    assert balances(seeded)["reserved"] == 10


@pytest.mark.parametrize("fn", ["pickup_claim", "cancel_claim"])
def test_other_volunteer_forbidden(seeded, fn):
    create(seeded, request())
    with pytest.raises(Forbidden):
        getattr(engine, fn)(seeded, get_settings(), cid(1), VOLUNTEER_2, deps())


def test_unknown_claim_404(seeded):
    with pytest.raises(NotFound):
        engine.pickup_claim(seeded, get_settings(), cid(99), VOLUNTEER, deps())


def test_racing_cancels_apply_once(seeded):
    create(seeded, request())
    s = get_settings()
    fake_db = Serialized(seeded)

    def cancel(_):
        try:
            engine.cancel_claim(fake_db, s, cid(1), VOLUNTEER, deps())
            return "ok"
        except InvalidState:
            return "409"

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(cancel, range(5)))
    assert results.count("ok") == 1
    assert balances(seeded) == SEED


# ------------------------------------------------------------ expiry / release


def expiring_settings():
    return load_settings(
        {
            "EMBER_ENV": "test",
            "AWS_REGION": "ap-south-1",
            "CLAIM_TIMER_ARN": "arn:aws:states:ap-south-1:000000000000:stateMachine:test",
            "CLAIM_TTL_SECONDS": "60",
        }
    )


def test_release_outcomes(seeded):
    s = expiring_settings()
    clock = FakeClock()
    claim, _ = create(seeded, request(), settings=s, d=deps(clock))
    assert (claim["expiry_enabled"], claim["expires_at"]) == (
        True,
        "2026-12-19T10:01:00.000Z",
    )

    assert engine.release_expired_claim(seeded, s, cid(1), deps(clock)) == "NOT_DUE"
    assert balances(seeded)["reserved"] == 10

    clock.advance(61)
    assert engine.release_expired_claim(seeded, s, cid(1), deps(clock)) == "EXPIRED"
    assert balances(seeded) == SEED
    # A repeated timer is a harmless no-op.
    assert engine.release_expired_claim(seeded, s, cid(1), deps(clock)) == "NOOP_STATUS"
    assert balances(seeded) == SEED
    assert engine.release_expired_claim(seeded, s, cid(99), deps(clock)) == "NOT_FOUND"


def test_timer_after_pickup_is_noop(seeded):
    s = expiring_settings()
    clock = FakeClock()
    create(seeded, request(), settings=s, d=deps(clock))
    engine.pickup_claim(seeded, s, cid(1), VOLUNTEER, deps(clock))
    clock.advance(120)
    assert engine.release_expired_claim(seeded, s, cid(1), deps(clock)) == "NOOP_STATUS"
    assert balances(seeded)["reserved"] == 10


def test_pickup_after_deadline_rejected(seeded):
    s = expiring_settings()
    clock = FakeClock()
    create(seeded, request(), settings=s, d=deps(clock))
    clock.advance(60)
    with pytest.raises(InvalidState):
        engine.pickup_claim(seeded, s, cid(1), VOLUNTEER, deps(clock))


def test_legacy_claims_never_expire(seeded):
    clock = FakeClock()
    create(seeded, request(), d=deps(clock))  # expiry disabled at creation
    clock.advance(10_000)
    outcome = engine.release_expired_claim(
        seeded, expiring_settings(), cid(1), deps(clock)
    )
    assert outcome == "NOOP_EXPIRY_DISABLED"
    assert balances(seeded)["reserved"] == 10


def test_old_timer_does_not_release_new_claim(seeded):
    s = expiring_settings()
    clock = FakeClock()
    create(seeded, request(1), settings=s, d=deps(clock))
    engine.cancel_claim(seeded, s, cid(1), VOLUNTEER, deps(clock))
    create(seeded, request(2), settings=s, d=deps(clock))
    clock.advance(120)
    assert engine.release_expired_claim(seeded, s, cid(1), deps(clock)) == "NOOP_STATUS"
    assert get(seeded, "claims", {"claim_id": cid(2)})["status"] == "CLAIMED"
