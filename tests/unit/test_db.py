from decimal import Decimal

import pytest

from core import db
from core.errors import ConfigError

SITES = "ember-test-sites"


def test_import_creates_no_client():
    import app.main  # noqa: F401

    assert db._clients == {}


def test_client_refuses_without_ember_env(monkeypatch):
    from core.config import reset_settings

    monkeypatch.delenv("EMBER_ENV")
    reset_settings()
    with pytest.raises(ConfigError):
        db.get_client()


def test_client_is_reused(ddb):
    assert db.get_client() is ddb


def test_to_item_converts_floats_and_drops_none():
    item = db.to_item({"lat": 28.61, "zoom": 11, "contact": None, "ok": True})
    assert item == {"lat": {"N": "28.61"}, "zoom": {"N": "11"}, "ok": {"BOOL": True}}


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_to_item_rejects_non_finite(bad):
    with pytest.raises(ValueError):
        db.to_item({"lat": bad})


def test_from_item_returns_plain_numbers():
    raw = {"qty": {"N": "10"}, "lat": {"N": "28.61"}, "tags": {"L": [{"S": "blanket"}]}}
    assert db.from_item(raw) == {"qty": 10, "lat": 28.61, "tags": ["blanket"]}
    assert not isinstance(db.from_item(raw)["qty"], Decimal)


def test_round_trip_through_moto(ddb):
    site = {
        "site_id": "s1",
        "region_id": "r1",
        "type": "POINT",
        "lat": 28.61,
        "lon": 77.2,
    }
    ddb.put_item(TableName=SITES, Item=db.to_item(site))
    stored = ddb.get_item(
        TableName=SITES, Key={"site_id": {"S": "s1"}}, ConsistentRead=True
    )
    assert db.from_item(stored["Item"]) == site


def _seed_sites(ddb, count: int) -> None:
    for i in range(count):
        kind = "POINT" if i % 2 == 0 else "SHELTER"
        ddb.put_item(
            TableName=SITES,
            Item=db.to_item({"site_id": f"s{i}", "region_id": "r1", "type": kind}),
        )
    ddb.put_item(
        TableName=SITES,
        Item=db.to_item({"site_id": "other", "region_id": "r2", "type": "POINT"}),
    )


def _region_query(**extra):
    return dict(
        TableName=SITES,
        IndexName="by_region",
        KeyConditionExpression="#r = :r",
        ExpressionAttributeNames={"#r": "region_id"},
        ExpressionAttributeValues={":r": db.to_value("r1")},
        **extra,
    )


def test_query_all_follows_pages(ddb):
    _seed_sites(ddb, 7)
    items = list(db.query_all(ddb, **_region_query(Limit=2)))
    assert sorted(i["site_id"] for i in items) == [f"s{i}" for i in range(7)]


def test_query_all_crosses_empty_filtered_pages_and_caps(ddb):
    _seed_sites(ddb, 9)
    query = _region_query(Limit=1)
    query["FilterExpression"] = "#t = :t"
    query["ExpressionAttributeNames"]["#t"] = "type"
    query["ExpressionAttributeValues"][":t"] = db.to_value("SHELTER")
    shelters = list(db.query_all(ddb, **query))
    assert len(shelters) == 4
    assert all(s["type"] == "SHELTER" for s in shelters)
    assert len(list(db.query_all(ddb, limit=2, **query))) == 2


def test_all_seven_tables_exist(ddb):
    names = ddb.list_tables()["TableNames"]
    assert len([n for n in names if n.startswith("ember-test-")]) == 7


def test_single_attempt_client_is_separate_and_reused(ddb):
    single = db.get_single_attempt_client()
    assert single is not ddb
    assert db.get_single_attempt_client() is single
    assert single.meta.config.retries["total_max_attempts"] == 1
    assert ddb.meta.config.retries["total_max_attempts"] == 2
