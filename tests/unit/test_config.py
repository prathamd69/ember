import pytest

from core.config import load_settings, parse_bool
from core.errors import ConfigError


def test_table_names_derive_from_ember_env():
    settings = load_settings({"EMBER_ENV": "dev"})
    assert settings.table("stock") == "ember-dev-stock"
    assert settings.table("claims") == "ember-dev-claims"
    assert len(settings.tables) == 7


def test_explicit_table_name_wins():
    settings = load_settings({"EMBER_ENV": "dev", "TABLE_CLAIMS": "custom-claims"})
    assert settings.table("claims") == "custom-claims"
    assert settings.table("needs") == "ember-dev-needs"


def test_missing_config_refuses_database():
    settings = load_settings({})
    with pytest.raises(ConfigError):
        settings.require_database()
    with pytest.raises(ConfigError):
        settings.table("stock")


def test_missing_region_refuses_database():
    settings = load_settings({"EMBER_ENV": "dev"})
    with pytest.raises(ConfigError):
        settings.require_database()


@pytest.mark.parametrize(
    "raw,expected", [("true", True), ("1", True), ("FALSE", False), (None, False)]
)
def test_parse_bool(raw, expected):
    assert parse_bool("X", raw) is expected


def test_parse_bool_rejects_garbage():
    with pytest.raises(ConfigError):
        parse_bool("STRICT_CAPACITY", "maybe")


@pytest.mark.parametrize("raw", ["0", "-5", "1.5", "abc"])
def test_claim_ttl_must_be_positive_int(raw):
    with pytest.raises(ConfigError):
        load_settings({"CLAIM_TTL_SECONDS": raw})


def test_claim_ttl_accepts_positive_int():
    assert load_settings({"CLAIM_TTL_SECONDS": "60"}).claim_ttl_seconds == 60
