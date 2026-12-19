"""Local mirror of the DynamoDB tables in spec section 2.

Used only by tests and the local demo. Pratham's SAM template is the real
source of truth; keep these keys and indexes identical to it.
"""

from collections.abc import Callable
from typing import Any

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


def create_table(client: Any, key: str, name_for: Callable[[str], str]) -> None:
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

    kwargs: dict[str, Any] = {
        "TableName": name_for(key),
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


def create_all(client: Any, name_for: Callable[[str], str]) -> None:
    for key in TABLE_SCHEMAS:
        create_table(client, key, name_for)
