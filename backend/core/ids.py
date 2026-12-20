"""Entity ID helpers. All entity IDs are canonical lowercase UUIDv4 strings."""

import uuid


def new_id() -> str:
    return str(uuid.uuid4())


def is_canonical_uuid4(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        return False
    return parsed.version == 4 and str(parsed) == value
