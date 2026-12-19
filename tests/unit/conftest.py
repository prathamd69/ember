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
