"""Shared test fixtures.

Every test runs with fake AWS credentials and a cleared settings/client cache,
so no unit test can ever reach real AWS.
"""

import pytest
from moto import mock_aws

from core import db
from core.config import TABLE_ENV_VARS, reset_settings

TEST_REGION = "ap-south-1"

# Exact keys and GSIs from the spec (section 2). All key attributes are strings.
TABLE_SCHEMAS: dict[str, dict] = {
    "regions": {"pk": "region_id"},
    "sites": {"pk": "site_id", "gsis": {"by_region": ("region_id", None)}},
    "stock": {
        "pk": "point_id",
        "sk": "item_type",
        "gsis": {"by_region": ("region_id", None)},
    },
    "needs": {
        "pk": "shelter_id",
        "sk": "item_type",
        "gsis": {"by_region": ("region_id", None)},
        "stream": True,
    },
    "volunteers": {"pk": "volunteer_id", "gsis": {"by_region": ("region_id", None)}},
    "claims": {
        "pk": "claim_id",
        "gsis": {
            "by_volunteer": ("volunteer_id", "created_at"),
            "by_region": ("region_id", "created_at"),
        },
    },
    "alerts": {"pk": "volunteer_id", "sk": "created_at"},
}


def table_name(key: str) -> str:
    return f"ember-test-{key}"


@pytest.fixture(autouse=True)
def safe_aws_env(monkeypatch):
    """Fake credentials and a clean config for every test."""
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("AWS_REGION", TEST_REGION)
    monkeypatch.setenv("AWS_DEFAULT_REGION", TEST_REGION)
    monkeypatch.setenv("EMBER_ENV", "test")
    for var, _ in TABLE_ENV_VARS.values():
        monkeypatch.delenv(var, raising=False)
    for var in ("DYNAMODB_ENDPOINT_URL", "DEMO_COORDINATOR_ID", "STRICT_CAPACITY"):
        monkeypatch.delenv(var, raising=False)
    reset_settings()
    db.reset_client()
    yield
    reset_settings()
    db.reset_client()


def create_table(client, key: str) -> None:
    spec = TABLE_SCHEMAS[key]
    attrs = {spec["pk"]}
    key_schema = [{"AttributeName": spec["pk"], "KeyType": "HASH"}]
    if spec.get("sk"):
        attrs.add(spec["sk"])
        key_schema.append({"AttributeName": spec["sk"], "KeyType": "RANGE"})

    gsis = []
    for index_name, (gsi_pk, gsi_sk) in spec.get("gsis", {}).items():
        attrs.add(gsi_pk)
        gsi_keys = [{"AttributeName": gsi_pk, "KeyType": "HASH"}]
        if gsi_sk:
            attrs.add(gsi_sk)
            gsi_keys.append({"AttributeName": gsi_sk, "KeyType": "RANGE"})
        gsis.append(
            {
                "IndexName": index_name,
                "KeySchema": gsi_keys,
                "Projection": {"ProjectionType": "ALL"},
            }
        )

    kwargs = {
        "TableName": table_name(key),
        "BillingMode": "PAY_PER_REQUEST",
        "KeySchema": key_schema,
        "AttributeDefinitions": [
            {"AttributeName": a, "AttributeType": "S"} for a in sorted(attrs)
        ],
    }
    if gsis:
        kwargs["GlobalSecondaryIndexes"] = gsis
    if spec.get("stream"):
        kwargs["StreamSpecification"] = {
            "StreamEnabled": True,
            "StreamViewType": "NEW_AND_OLD_IMAGES",
        }
    client.create_table(**kwargs)


@pytest.fixture
def ddb():
    """A moto-mocked DynamoDB with all seven Ember tables. Yields the shared client."""
    with mock_aws():
        client = db.get_client()
        for key in TABLE_SCHEMAS:
            create_table(client, key)
        yield client


# ---------- deterministic seed data (spec section 8 fixture) ----------

REGION = "demo-north"
OTHER_REGION = "demo-south"
POINT = "10000000-0000-4000-8000-000000000001"
POINT_2 = "10000000-0000-4000-8000-000000000002"
OTHER_REGION_POINT = "10000000-0000-4000-8000-000000000009"
SHELTER = "20000000-0000-4000-8000-000000000001"
SHELTER_2 = "20000000-0000-4000-8000-000000000002"
OTHER_REGION_SHELTER = "20000000-0000-4000-8000-000000000009"
VOLUNTEER = "30000000-0000-4000-8000-000000000001"
VOLUNTEER_2 = "30000000-0000-4000-8000-000000000002"
SEED_TIME = "2026-12-19T00:00:00.000Z"


def put(client, key: str, item: dict) -> None:
    client.put_item(TableName=table_name(key), Item=db.to_item(item))


def get(client, key: str, item_key: dict) -> dict | None:
    response = client.get_item(
        TableName=table_name(key),
        Key={k: db.to_value(v) for k, v in item_key.items()},
        ConsistentRead=True,
    )
    return db.from_item(response["Item"]) if "Item" in response else None


def _region(region_id: str, items: list[str], cold_index: float = 0) -> dict:
    return {
        "region_id": region_id,
        "name": region_id.replace("-", " ").title(),
        "center_lat": 28.61,
        "center_lon": 77.21,
        "zoom": 11,
        "item_types": items,
        "claim_ttl_seconds": 900,
        "cold_threshold_c": 10,
        "weather_lat": 28.61,
        "weather_lon": 77.21,
        "timezone": "Asia/Kolkata",
        "cold_index": cold_index,
    }


def _site(site_id: str, kind: str, region_id: str, name: str) -> dict:
    return {
        "site_id": site_id,
        "type": kind,
        "region_id": region_id,
        "name": name,
        "lat": 28.6,
        "lon": 77.2,
        "contact": "private-contact",
    }


def _stock(point_id: str, item: str, region_id: str, opening: int) -> dict:
    return {
        "point_id": point_id,
        "item_type": item,
        "region_id": region_id,
        "available": opening,
        "reserved": 0,
        "delivered": 0,
        "donated": opening,
        "updated_at": SEED_TIME,
    }


def _need(
    shelter_id: str, item: str, region_id: str, remaining: int, urgency: int
) -> dict:
    return {
        "shelter_id": shelter_id,
        "item_type": item,
        "region_id": region_id,
        "need_remaining": remaining,
        "in_transit": 0,
        "delivered": 0,
        "urgency": urgency,
        "updated_at": SEED_TIME,
        "change_kind": "SEED",
        "change_id": "seed",
    }


@pytest.fixture
def seeded(ddb):
    """Two regions; point holds 20 blankets, shelter needs 10 at urgency 3."""
    put(ddb, "regions", _region(REGION, ["blanket", "jacket"], cold_index=0.5))
    put(ddb, "regions", _region(OTHER_REGION, ["blanket"]))
    for site in (
        _site(POINT, "POINT", REGION, "Point One"),
        _site(POINT_2, "POINT", REGION, "Point Two"),
        _site(SHELTER, "SHELTER", REGION, "Shelter One"),
        _site(SHELTER_2, "SHELTER", REGION, "Shelter Two"),
        _site(OTHER_REGION_POINT, "POINT", OTHER_REGION, "South Point"),
        _site(OTHER_REGION_SHELTER, "SHELTER", OTHER_REGION, "South Shelter"),
    ):
        put(ddb, "sites", site)
    for point in (POINT, POINT_2):
        for item in ("blanket", "jacket"):
            put(ddb, "stock", _stock(point, item, REGION, 20 if point == POINT else 0))
    put(ddb, "stock", _stock(OTHER_REGION_POINT, "blanket", OTHER_REGION, 5))
    for shelter in (SHELTER, SHELTER_2):
        for item in ("blanket", "jacket"):
            remaining = 10 if shelter == SHELTER and item == "blanket" else 0
            put(
                ddb,
                "needs",
                _need(shelter, item, REGION, remaining, 3 if remaining else 1),
            )
    put(ddb, "needs", _need(OTHER_REGION_SHELTER, "blanket", OTHER_REGION, 4, 1))
    for vid, name in ((VOLUNTEER, "Asha"), (VOLUNTEER_2, "Ravi")):
        put(
            ddb,
            "volunteers",
            {
                "volunteer_id": vid,
                "region_id": REGION,
                "name": name,
                "vehicle_capacity": 20,
                "lat": 28.6,
                "lon": 77.2,
            },
        )
    return ddb
