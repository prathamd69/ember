import json

import pytest
from conftest import OTHER_REGION_POINT, POINT, REGION, SHELTER, VOLUNTEER, get, put
from fastapi.testclient import TestClient

from app.main import app
from core import intake
from core.config import reset_settings
from core.models import Confidence

client = TestClient(app)
ALIASES = intake.alias_map({"item_types": ["blanket", "jacket"]})
MODEL = "test-model"


def parsed(text, aliases=ALIASES):
    return {i.item_type: i.qty for i in intake.fallback_parse(text, aliases)}


# ---------------------------------------------------------------- fallback


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("20 kambal", {"blanket": 20}),
        ("kambal 20", {"blanket": 20}),
        ("Blankets: 15", {"blanket": 15}),
        ("20x blankets", {"blanket": 20}),
        ("20 nayi kambal aur 5 jackets", {"blanket": 20, "jacket": 5}),
        ("das kambal, paanch jacket", {"blanket": 10, "jacket": 5}),
        ("5 kambal and 3 blankets", {"blanket": 8}),
        ("ek razai", {"blanket": 1}),
        ("20 sweaters", {}),  # not a region item here
        ("0 kambal", {}),
        ("999999 kambal", {}),  # absurd line is dropped, not guessed
        ("kuch kambal hai", {}),  # no number, no guess
        ("", {}),
    ],
)
def test_fallback_parser(text, expected):
    assert parsed(text) == expected


def test_aliases_only_map_to_region_items_and_region_can_add_more():
    assert "topi" not in ALIASES  # cap is not offered
    extra = intake.alias_map(
        {"item_types": ["blanket"], "item_aliases": {"Lihaf": "blanket", "x": "stove"}}
    )
    assert extra["lihaf"] == "blanket"
    assert "x" not in extra


# ---------------------------------------------------------------- model


class FakeBedrock:
    def __init__(self, text=None, error=None):
        self.text, self.error, self.calls = text, error, []

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return {"output": {"message": {"content": [{"text": self.text}]}}}


def answer(items, confidence="HIGH", fence=False):
    text = json.dumps({"items": items, "confidence": confidence})
    return f"```json\n{text}\n```" if fence else text


def test_model_valid_answer_keeps_confidence():
    fake = FakeBedrock(answer([{"item_type": "blanket", "qty": 20}], fence=True))
    items, conf = intake.model_parse(fake, MODEL, "20 kambal", ALIASES)
    assert [(i.item_type, i.qty) for i in items] == [("blanket", 20)]
    assert conf is Confidence.HIGH
    call = fake.calls[0]
    assert call["modelId"] == MODEL
    assert "blanket, jacket" in call["system"][0]["text"]
    assert call["messages"][0]["content"][0]["text"] == "20 kambal"


@pytest.mark.parametrize(
    "bad",
    [
        {"item_type": "stove", "qty": 2},
        {"item_type": "jacket", "qty": "2"},
        {"item_type": "jacket", "qty": 2.5},
        {"item_type": "jacket", "qty": True},
        {"item_type": "jacket", "qty": 0},
        {"item_type": "jacket", "qty": -1},
        "jacket",
    ],
)
def test_model_bad_lines_are_dropped_and_lower_confidence(bad):
    fake = FakeBedrock(answer([{"item_type": "Kambal", "qty": 4}, bad]))
    items, conf = intake.model_parse(fake, MODEL, "x", ALIASES)
    assert [(i.item_type, i.qty) for i in items] == [("blanket", 4)]
    assert conf is Confidence.LOW


@pytest.mark.parametrize(
    "text",
    ["not json", answer([]), answer([{"item_type": "stove", "qty": 1}]), "[1, 2]"],
)
def test_model_useless_answer_raises(text):
    with pytest.raises(ValueError):
        intake.model_parse(FakeBedrock(text), MODEL, "x", ALIASES)


# ---------------------------------------------------------------- entry point


def stock_snapshot(ddb):
    return get(ddb, "stock", {"point_id": POINT, "item_type": "blanket"})


def with_model(monkeypatch, fake):
    monkeypatch.setenv("BEDROCK_MODEL_ID", MODEL)
    reset_settings()
    monkeypatch.setattr(intake, "get_bedrock_client", lambda _s: fake)


def as_point(pid=POINT):
    return {"X-Role": "point", "X-User-Id": pid}


def test_api_without_model_uses_fallback_and_never_writes(seeded):
    before = stock_snapshot(seeded)
    response = client.post(
        "/v1/intake/parse",
        json={"point_id": POINT, "text": "20 kambal aur 3 jacket"},
        headers=as_point(),
    )
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {"item_type": "blanket", "qty": 20},
            {"item_type": "jacket", "qty": 3},
        ],
        "confidence": "LOW",
        "needs_confirmation": True,
    }
    assert stock_snapshot(seeded) == before


def test_api_with_model(seeded, monkeypatch):
    fake = FakeBedrock(answer([{"item_type": "jacket", "qty": 7}]))
    with_model(monkeypatch, fake)
    body = client.post(
        "/v1/intake/parse",
        json={"point_id": POINT, "text": "saat jacket"},
        headers=as_point(),
    ).json()
    assert body["items"] == [{"item_type": "jacket", "qty": 7}]
    assert body["confidence"] == "HIGH"


@pytest.mark.parametrize(
    "fake", [FakeBedrock(error=RuntimeError("no access")), FakeBedrock("garbage")]
)
def test_api_model_failure_falls_back(seeded, monkeypatch, fake):
    with_model(monkeypatch, fake)
    body = client.post(
        "/v1/intake/parse",
        json={"point_id": POINT, "text": "20 kambal"},
        headers=as_point(),
    ).json()
    assert body == {
        "items": [{"item_type": "blanket", "qty": 20}],
        "confidence": "LOW",
        "needs_confirmation": True,
    }


def test_api_uses_the_points_own_region(seeded):
    region = get(seeded, "regions", {"region_id": REGION})
    put(seeded, "regions", {**region, "item_aliases": {"lihaf": "blanket"}})
    body = client.post(
        "/v1/intake/parse",
        json={"point_id": POINT, "text": "4 lihaf"},
        headers=as_point(),
    ).json()
    assert body["items"] == [{"item_type": "blanket", "qty": 4}]
    south = client.post(
        "/v1/intake/parse",
        json={"point_id": OTHER_REGION_POINT, "text": "4 jacket"},
        headers=as_point(OTHER_REGION_POINT),
    ).json()
    assert south["items"] == []  # demo-south only offers blankets


def test_api_access_rules(seeded):
    body = {"point_id": POINT, "text": "20 kambal"}
    other = client.post(
        "/v1/intake/parse", json=body, headers=as_point(OTHER_REGION_POINT)
    )
    assert other.status_code == 403
    vol = client.post(
        "/v1/intake/parse",
        json=body,
        headers={"X-Role": "volunteer", "X-User-Id": VOLUNTEER},
    )
    assert vol.status_code == 403
    shelter_as_point = client.post(
        "/v1/intake/parse",
        json={"point_id": SHELTER, "text": "20 kambal"},
        headers=as_point(SHELTER),
    )
    assert shelter_as_point.status_code == 404
    too_long = client.post(
        "/v1/intake/parse",
        json={"point_id": POINT, "text": "x" * 1001},
        headers=as_point(),
    )
    assert too_long.status_code == 422
