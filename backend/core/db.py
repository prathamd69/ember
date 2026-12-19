"""Low-level DynamoDB access: lazy client, number-safe serializers, pagination.

- No AWS call or client creation happens at import time.
- The client is created on first use and reused (good for Lambda warm starts).
- Callers may inject their own client (tests, scripts).
"""

import math
from collections.abc import Iterator, Mapping
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.config import Config

from core.config import Settings, get_settings

_serializer = TypeSerializer()
_deserializer = TypeDeserializer()
_client: Any = None

# SDK retries stay small: the claim engine adds its own bounded retries.
_BOTO_CONFIG = Config(retries={"max_attempts": 2, "mode": "standard"})


def get_client(settings: Settings | None = None) -> Any:
    """Return the shared low-level DynamoDB client, creating it on first use."""
    global _client
    if _client is None:
        settings = settings or get_settings()
        settings.require_database()
        _client = boto3.client(
            "dynamodb",
            region_name=settings.aws_region,
            endpoint_url=settings.dynamodb_endpoint_url,
            config=_BOTO_CONFIG,
        )
    return _client


def reset_client() -> None:
    """Forget the cached client (used by tests)."""
    global _client
    _client = None


def _to_dynamo_value(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Cannot store NaN or infinity in DynamoDB.")
        return Decimal(str(value))
    if isinstance(value, Mapping):
        return {k: _to_dynamo_value(v) for k, v in value.items() if v is not None}
    if isinstance(value, list | tuple):
        return [_to_dynamo_value(v) for v in value]
    return value


def to_item(data: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Python dict -> low-level DynamoDB item. Drops None (unset optional fields)."""
    return {
        key: _serializer.serialize(_to_dynamo_value(value))
        for key, value in data.items()
        if value is not None
    }


def to_value(value: Any) -> dict[str, Any]:
    """Serialize one value, e.g. for ExpressionAttributeValues."""
    return _serializer.serialize(_to_dynamo_value(value))


def _from_dynamo_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _from_dynamo_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_dynamo_value(v) for v in value]
    if isinstance(value, set):
        return sorted(_from_dynamo_value(v) for v in value)
    return value


def from_item(item: Mapping[str, Any]) -> dict[str, Any]:
    """Low-level DynamoDB item -> plain Python dict with int/float numbers."""
    return {
        key: _from_dynamo_value(_deserializer.deserialize(v)) for key, v in item.items()
    }


def query_all(
    client: Any, limit: int | None = None, **kwargs: Any
) -> Iterator[dict[str, Any]]:
    """Run a Query and follow LastEvaluatedKey, including through empty filtered pages.

    `limit` caps how many items are yielded (applied after any FilterExpression).
    """
    yield from _paginate(client.query, limit, kwargs)


def scan_all(
    client: Any, limit: int | None = None, **kwargs: Any
) -> Iterator[dict[str, Any]]:
    """Scan with pagination. Only for small tables (region picker, diagnostics)."""
    yield from _paginate(client.scan, limit, kwargs)


def _paginate(
    call: Any, limit: int | None, kwargs: dict[str, Any]
) -> Iterator[dict[str, Any]]:
    yielded = 0
    request = dict(kwargs)
    while True:
        page = call(**request)
        for raw in page.get("Items", []):
            yield from_item(raw)
            yielded += 1
            if limit is not None and yielded >= limit:
                return
        last_key = page.get("LastEvaluatedKey")
        if not last_key:
            return
        request["ExclusiveStartKey"] = last_key
