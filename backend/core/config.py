"""Validated settings read from environment variables.

Nothing here touches AWS. Settings are read when first needed, so importing
the app (for docs or OpenAPI export) works with no configuration at all.
"""

import os
from collections.abc import Mapping
from functools import lru_cache

from pydantic import BaseModel, ConfigDict, Field

from core.errors import ConfigError

# Table key in Settings.tables -> (environment variable, name suffix)
TABLE_ENV_VARS: dict[str, tuple[str, str]] = {
    "regions": ("TABLE_REGIONS", "regions"),
    "sites": ("TABLE_SITES", "sites"),
    "stock": ("TABLE_STOCK", "stock"),
    "needs": ("TABLE_NEEDS", "needs"),
    "volunteers": ("TABLE_VOLUNTEERS", "volunteers"),
    "claims": ("TABLE_CLAIMS", "claims"),
    "alerts": ("TABLE_ALERTS", "alerts"),
}

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off", ""}


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    ember_env: str | None = None
    aws_region: str | None = None
    dynamodb_endpoint_url: str | None = None
    tables: dict[str, str] = Field(default_factory=dict)
    table_operations: str | None = None
    claim_ttl_seconds: int | None = Field(default=None, gt=0)
    claim_timer_arn: str | None = None
    alert_topic_arn: str | None = None
    bedrock_model_id: str | None = None
    strict_capacity: bool = False
    demo_coordinator_id: str | None = None

    def table(self, key: str) -> str:
        """Return the physical table name, or fail loudly if unconfigured."""
        name = self.tables.get(key)
        if not name:
            raise ConfigError(
                f"Table '{key}' is not configured. Set EMBER_ENV or "
                f"{TABLE_ENV_VARS[key][0]}."
            )
        return name

    def require_database(self) -> None:
        """Refuse to build a database client without explicit configuration."""
        if not self.ember_env:
            raise ConfigError("EMBER_ENV is not set; refusing to contact DynamoDB.")
        if not self.aws_region:
            raise ConfigError("AWS_REGION is not set; refusing to contact DynamoDB.")


def parse_bool(name: str, raw: str | None) -> bool:
    if raw is None:
        return False
    value = raw.strip().lower()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise ConfigError(f"{name} must be true or false, got '{raw}'.")


def _optional(env: Mapping[str, str], name: str) -> str | None:
    value = env.get(name, "").strip()
    return value or None


def _optional_positive_int(env: Mapping[str, str], name: str) -> int | None:
    raw = _optional(env, name)
    if raw is None:
        return None
    if not raw.isdigit() or int(raw) <= 0:
        raise ConfigError(f"{name} must be a positive whole number, got '{raw}'.")
    return int(raw)


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Build Settings from a mapping (defaults to os.environ)."""
    env = os.environ if env is None else env
    ember_env = _optional(env, "EMBER_ENV")

    tables: dict[str, str] = {}
    for key, (var, suffix) in TABLE_ENV_VARS.items():
        explicit = _optional(env, var)
        if explicit:
            tables[key] = explicit
        elif ember_env:
            tables[key] = f"ember-{ember_env}-{suffix}"

    return Settings(
        ember_env=ember_env,
        aws_region=_optional(env, "AWS_REGION") or _optional(env, "AWS_DEFAULT_REGION"),
        dynamodb_endpoint_url=_optional(env, "DYNAMODB_ENDPOINT_URL"),
        tables=tables,
        table_operations=_optional(env, "TABLE_OPERATIONS"),
        claim_ttl_seconds=_optional_positive_int(env, "CLAIM_TTL_SECONDS"),
        claim_timer_arn=_optional(env, "CLAIM_TIMER_ARN"),
        alert_topic_arn=_optional(env, "ALERT_TOPIC_ARN"),
        bedrock_model_id=_optional(env, "BEDROCK_MODEL_ID"),
        strict_capacity=parse_bool("STRICT_CAPACITY", env.get("STRICT_CAPACITY")),
        demo_coordinator_id=_optional(env, "DEMO_COORDINATOR_ID"),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Settings for the running process, read once. Tests call reset_settings()."""
    return load_settings()


def reset_settings() -> None:
    get_settings.cache_clear()
