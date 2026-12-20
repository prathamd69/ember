import pytest
from conftest import (
    POINT,
    POINT_2,
    SHELTER,
    SHELTER_2,
    VOLUNTEER,
    VOLUNTEER_2,
    get,
    put,
    table_name,
)
from fastapi.testclient import TestClient

from app.main import app
from core import alerts, db, needs
from core import claims as engine
from core.config import get_settings, reset_settings
from handlers import stream_alerts

client = TestClient(app)
TOPIC = "arn:aws:sns:ap-south-1:000000000000:ember-alerts"
CLAIM = "40000000-0000-4000-8000-000000000001"


class FakeSns:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def publish(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("sns down")
        return {"MessageId": "m-1"}


def need_row(ddb, shelter=SHELTER_2, item="blanket"):
    return get(ddb, "needs", {"shelter_id": shelter, "item_type": item})


def record(old, new, event="MODIFY", seq="1"):
    return {
        "eventName": event,
        "dynamodb": {
            "SequenceNumber": seq,
            "OldImage": db.to_item(old),
            "NewImage": db.to_item(new),
        },
    }


def active_claim(ddb, volunteer=VOLUNTEER, claim_id=CLAIM):
    engine.create_claim(
        ddb,
        get_settings(),
        {
            "claim_id": claim_id,
            "volunteer_id": volunteer,
            "point_id": POINT,
            "shelter_id": SHELTER,
            "item_type": "blanket",
            "qty": 5,
        },
        volunteer,
    )


def shelter_raises_need(ddb, delta=5, shelter=SHELTER_2):
    old = need_row(ddb, shelter)
    new, _ = needs.adjust_need(ddb, get_settings(), shelter, "blanket", delta)
    return record(old, new)


def stored_alerts(ddb, volunteer=VOLUNTEER):
    rows = ddb.query(
        TableName=table_name("alerts"),
        KeyConditionExpression="volunteer_id = :v",
        ExpressionAttributeValues={":v": {"S": volunteer}},
    )["Items"]
    return [db.from_item(r) for r in rows]


# ---------------------------------------------------------------- filtering


def test_shelter_increase_creates_one_alert_per_active_volunteer(seeded):
    active_claim(seeded)
    result = alerts.process_record(seeded, get_settings(), shelter_raises_need(seeded))
    assert result == {"alerts": 1, "published": 0}
    [row] = stored_alerts(seeded)
    assert row["payload"] == {
        "shelter_id": SHELTER_2,
        "item_type": "blanket",
        "extra_qty": 5,
        "suggested_point_id": POINT,  # the only point with blankets
        "extra_km": 0,
    }
    assert row["publish_state"] == "PENDING"
    assert row["created_at"].endswith("#" + row["source_change_id"])
    assert "private-contact" not in row["message"]
    assert stored_alerts(seeded, VOLUNTEER_2) == []  # no active work, no alert


def test_replay_does_not_duplicate(seeded):
    active_claim(seeded)
    rec = shelter_raises_need(seeded)
    alerts.process_record(seeded, get_settings(), rec)
    first = stored_alerts(seeded)
    alerts.process_record(seeded, get_settings(), rec)
    assert stored_alerts(seeded) == first


@pytest.mark.parametrize("kind", ["CANCEL", "EXPIRE", "CLAIM", "DELIVER", "SEED"])
def test_non_shelter_increases_are_ignored(seeded, kind):
    active_claim(seeded)
    old = need_row(seeded)
    new = {**old, "need_remaining": 9, "change_kind": kind, "change_id": "c1"}
    assert (
        alerts.process_record(seeded, get_settings(), record(old, new))["alerts"] == 0
    )


def test_decrease_insert_and_urgency_only_are_ignored(seeded):
    active_claim(seeded)
    s = get_settings()
    old = {**need_row(seeded, SHELTER), "change_kind": "SEED"}
    lower = {
        **old,
        "need_remaining": 1,
        "change_kind": "SHELTER_EDIT",
        "change_id": "x",
    }
    assert alerts.need_increase(record(old, lower)) is None
    assert (
        alerts.need_increase(record(old, {**lower, "need_remaining": 99}, "INSERT"))
        is None
    )
    new, _ = needs.adjust_need(seeded, s, SHELTER_2, "blanket", 0, urgency=3)
    assert (
        alerts.process_record(seeded, s, record(need_row(seeded), new))["alerts"] == 0
    )


def test_rechecks_current_need(seeded):
    active_claim(seeded)
    rec = shelter_raises_need(seeded)
    needs.adjust_need(seeded, get_settings(), SHELTER_2, "blanket", -5)  # covered
    assert alerts.process_record(seeded, get_settings(), rec)["alerts"] == 0


def test_skips_volunteer_without_position(seeded):
    active_claim(seeded)
    row = get(seeded, "volunteers", {"volunteer_id": VOLUNTEER})
    put(seeded, "volunteers", {k: v for k, v in row.items() if k not in ("lat", "lon")})
    assert (
        alerts.process_record(seeded, get_settings(), shelter_raises_need(seeded))[
            "alerts"
        ]
        == 0
    )


def test_no_stock_means_no_alert(seeded):
    active_claim(seeded)
    for point in (POINT, POINT_2):
        row = get(seeded, "stock", {"point_id": point, "item_type": "blanket"})
        put(seeded, "stock", {**row, "available": 0})
    assert (
        alerts.process_record(seeded, get_settings(), shelter_raises_need(seeded))[
            "alerts"
        ]
        == 0
    )


def test_picks_point_with_smallest_detour(seeded):
    active_claim(seeded)
    for point, lat in ((POINT, 28.9), (POINT_2, 28.61)):
        site = get(seeded, "sites", {"site_id": point})
        put(seeded, "sites", {**site, "lat": lat})
        row = get(seeded, "stock", {"point_id": point, "item_type": "blanket"})
        put(seeded, "stock", {**row, "available": max(row["available"], 3)})
    alerts.process_record(seeded, get_settings(), shelter_raises_need(seeded))
    [row] = stored_alerts(seeded)
    assert row["payload"]["suggested_point_id"] == POINT_2
    assert row["payload"]["extra_qty"] == 3  # limited by that point's stock
    assert row["payload"]["extra_km"] > 0


def test_detour_is_estimated_and_never_negative():
    here = (28.6, 77.2)
    assert alerts.detour_km(here, here, here, here) == 0
    on_the_way = alerts.detour_km(
        (28.0, 77.2), (28.5, 77.2), (28.5, 77.2), (29.0, 77.2)
    )
    assert on_the_way == pytest.approx(0, abs=1e-6)
    assert alerts.detour_km(here, (28.7, 77.2), here, here) > 0


# ---------------------------------------------------------------- SNS


def with_topic(monkeypatch):
    monkeypatch.setenv("ALERT_TOPIC_ARN", TOPIC)
    reset_settings()
    return get_settings()


def test_sns_publish_marks_sent_once(seeded, monkeypatch):
    s = with_topic(monkeypatch)
    active_claim(seeded)
    rec = shelter_raises_need(seeded)
    sns = FakeSns()
    assert alerts.process_record(seeded, s, rec, sns=sns)["published"] == 1
    assert stored_alerts(seeded)[0]["publish_state"] == "SENT"
    call = sns.calls[0]
    assert call["TopicArn"] == TOPIC
    assert call["MessageAttributes"]["volunteer_id"]["StringValue"] == VOLUNTEER
    assert alerts.process_record(seeded, s, rec, sns=sns)["published"] == 0
    assert len(sns.calls) == 1


def test_sns_failure_keeps_pending_and_retry_sends(seeded, monkeypatch):
    s = with_topic(monkeypatch)
    active_claim(seeded)
    rec = shelter_raises_need(seeded)
    with pytest.raises(RuntimeError):
        alerts.process_record(seeded, s, rec, sns=FakeSns(fail=True))
    assert stored_alerts(seeded)[0]["publish_state"] == "PENDING"
    assert alerts.process_record(seeded, s, rec, sns=FakeSns())["published"] == 1
    assert len(stored_alerts(seeded)) == 1


# ---------------------------------------------------------------- handler


def test_handler_reports_first_failure(seeded, monkeypatch):
    with_topic(monkeypatch)
    monkeypatch.setattr(alerts, "get_sns_client", lambda _s: FakeSns(fail=True))
    active_claim(seeded)
    rec = shelter_raises_need(seeded)
    rec["dynamodb"]["SequenceNumber"] = "7"
    result = stream_alerts.handler({"Records": [rec]})
    assert result == {"batchItemFailures": [{"itemIdentifier": "7"}]}


def test_handler_ok_without_topic(seeded):
    active_claim(seeded)
    event = {"Records": [shelter_raises_need(seeded), {"eventName": "REMOVE"}]}
    assert stream_alerts.handler(event) == {"batchItemFailures": []}
    assert len(stored_alerts(seeded)) == 1


# ---------------------------------------------------------------- API


def as_v(vid=VOLUNTEER):
    return {"X-Role": "volunteer", "X-User-Id": vid}


def test_list_alerts_newest_first_public_fields(seeded):
    active_claim(seeded)
    s = get_settings()
    alerts.process_record(seeded, s, shelter_raises_need(seeded, 2))
    alerts.process_record(seeded, s, shelter_raises_need(seeded, 3))
    response = client.get(
        "/v1/alerts", params={"volunteer_id": VOLUNTEER}, headers=as_v()
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 2
    assert body[0]["created_at"] >= body[1]["created_at"]
    assert "#" not in body[0]["created_at"]
    assert set(body[0]) == {"alert_id", "type", "message", "payload", "created_at"}
    assert body[0]["type"] == "NEED_CHANGED"
    assert body[0]["payload"]["shelter_id"] == SHELTER_2


def test_list_alerts_empty_and_owner_only(seeded):
    ok = client.get("/v1/alerts", params={"volunteer_id": VOLUNTEER}, headers=as_v())
    assert (ok.status_code, ok.json()) == (200, [])
    other = client.get(
        "/v1/alerts", params={"volunteer_id": VOLUNTEER_2}, headers=as_v()
    )
    assert other.status_code == 403
