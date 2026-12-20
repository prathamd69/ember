import pytest
from fastapi.testclient import TestClient

from app.main import app
from core.config import reset_settings

client = TestClient(app)

POINT = "10000000-0000-4000-8000-000000000001"
SHELTER = "20000000-0000-4000-8000-000000000001"
VOLUNTEER = "30000000-0000-4000-8000-000000000001"
OTHER_VOLUNTEER = "30000000-0000-4000-8000-000000000002"
CLAIM = "40000000-0000-4000-8000-000000000001"
COORDINATOR = "50000000-0000-4000-8000-000000000001"

EXPECTED_OPERATIONS = {
    ("get", "/v1/regions"): "listRegions",
    ("get", "/v1/board"): "getBoard",
    ("get", "/v1/volunteers"): "listVolunteers",
    ("post", "/v1/donations"): "createDonation",
    ("post", "/v1/needs"): "adjustNeed",
    ("post", "/v1/claims"): "createClaim",
    ("get", "/v1/claims"): "listClaims",
    ("post", "/v1/claims/{claim_id}/pickup"): "pickupClaim",
    ("post", "/v1/claims/{claim_id}/deliver"): "deliverClaim",
    ("post", "/v1/claims/{claim_id}/cancel"): "cancelClaim",
    ("post", "/v1/claims/{claim_id}/confirm"): "confirmClaim",
    ("get", "/v1/alerts"): "listAlerts",
    ("get", "/v1/runs/suggest"): "suggestRun",
    ("post", "/v1/intake/parse"): "parseIntake",
    ("get", "/v1/health/invariant"): "getInvariantHealth",
}

CLAIM_BODY = {
    "claim_id": CLAIM,
    "volunteer_id": VOLUNTEER,
    "point_id": POINT,
    "shelter_id": SHELTER,
    "item_type": "blanket",
    "qty": 10,
}


def as_(role: str, user_id: str) -> dict:
    return {"X-Role": role, "X-User-Id": user_id}


def schema() -> dict:
    return app.openapi()


def test_exactly_the_15_operations_with_stable_ids():
    found = {
        (method, path): op["operationId"]
        for path, methods in schema()["paths"].items()
        for method, op in methods.items()
    }
    assert found == EXPECTED_OPERATIONS


@pytest.mark.parametrize(
    "method,path,code",
    [
        ("post", "/v1/donations", "201"),
        ("post", "/v1/claims", "201"),
        ("post", "/v1/needs", "200"),
        ("get", "/v1/board", "200"),
    ],
)
def test_success_status_codes(method, path, code):
    assert code in schema()["paths"][path][method]["responses"]


def test_create_claim_documents_replay_and_conflict():
    responses = schema()["paths"]["/v1/claims"]["post"]["responses"]
    assert {"200", "201", "403", "409", "422"} <= set(responses)


def test_actor_headers_are_documented():
    params = schema()["paths"]["/v1/claims"]["post"]["parameters"]
    assert {p["name"] for p in params} == {"X-Role", "X-User-Id"}


def test_public_picker_routes_need_no_headers(ddb):
    assert client.get("/v1/regions").status_code == 200
    assert (
        client.get("/v1/volunteers", params={"region_id": "demo-north"}).status_code
        == 404  # empty database: region not found
    )


def test_unwired_route_fails_explicitly_not_fake_success():
    response = client.get(
        "/v1/alerts",
        params={"volunteer_id": VOLUNTEER},
        headers=as_("volunteer", VOLUNTEER),
    )
    assert response.status_code == 501
    assert response.json() == {
        "error": {
            "code": "NOT_IMPLEMENTED",
            "message": "This operation is not available yet.",
            "details": {},
        }
    }


@pytest.mark.parametrize(
    "headers",
    [{}, as_("point", POINT), as_("volunteer", OTHER_VOLUNTEER)],
)
def test_claim_create_rejects_wrong_actor(headers):
    response = client.post("/v1/claims", json=CLAIM_BODY, headers=headers)
    assert response.status_code == 403


@pytest.mark.parametrize("qty", [0, -1, 1.5, 10.0, "10", True, None])
def test_claim_qty_must_be_strict_positive_int(qty):
    body = {**CLAIM_BODY, "qty": qty}
    response = client.post("/v1/claims", json=body, headers=as_("volunteer", VOLUNTEER))
    assert response.status_code == 422


def test_claim_rejects_unknown_field_and_bad_ids():
    headers = as_("volunteer", VOLUNTEER)
    assert (
        client.post(
            "/v1/claims", json={**CLAIM_BODY, "x": 1}, headers=headers
        ).status_code
        == 422
    )
    bad = {**CLAIM_BODY, "point_id": "not-a-uuid"}
    assert client.post("/v1/claims", json=bad, headers=headers).status_code == 422
    upper = {**CLAIM_BODY, "item_type": "Blanket"}
    assert client.post("/v1/claims", json=upper, headers=headers).status_code == 422


def test_donation_owner_and_validation(ddb):
    body = {"point_id": POINT, "item_type": "blanket", "qty": 20}
    # Valid and authorised: reaches the real database, which has no seeded rows.
    assert (
        client.post("/v1/donations", json=body, headers=as_("point", POINT)).status_code
        == 404
    )
    other = "10000000-0000-4000-8000-000000000002"
    assert (
        client.post("/v1/donations", json=body, headers=as_("point", other)).status_code
        == 403
    )
    assert (
        client.post(
            "/v1/donations", json=body, headers=as_("shelter", POINT)
        ).status_code
        == 403
    )
    bad = {**body, "qty": 2.5}
    assert (
        client.post("/v1/donations", json=bad, headers=as_("point", POINT)).status_code
        == 422
    )


@pytest.mark.parametrize(
    "body,status",
    [
        ({"delta": -5}, 404),
        ({"delta": 10, "urgency": 3}, 404),
        ({"delta": 0, "urgency": 2}, 404),
        ({"delta": 0}, 422),
        ({"delta": 1.5}, 422),
        ({"delta": 5, "urgency": 4}, 422),
    ],
)
def test_need_adjust_validation(ddb, body, status):
    full = {"shelter_id": SHELTER, "item_type": "blanket", **body}
    response = client.post("/v1/needs", json=full, headers=as_("shelter", SHELTER))
    assert response.status_code == status


def test_list_claims_needs_exactly_one_filter():
    headers = as_("volunteer", VOLUNTEER)
    assert client.get("/v1/claims", headers=headers).status_code == 422
    both = {"volunteer_id": VOLUNTEER, "region_id": "demo-north"}
    assert client.get("/v1/claims", params=both, headers=headers).status_code == 422
    assert (
        client.get(
            "/v1/claims",
            params={"volunteer_id": VOLUNTEER, "limit": 101},
            headers=headers,
        ).status_code
        == 422
    )


def test_list_claims_feed_ownership(ddb, monkeypatch):
    own = client.get(
        "/v1/claims",
        params={"volunteer_id": VOLUNTEER},
        headers=as_("volunteer", VOLUNTEER),
    )
    assert own.status_code == 200 and own.json() == []
    other = client.get(
        "/v1/claims",
        params={"volunteer_id": OTHER_VOLUNTEER},
        headers=as_("volunteer", VOLUNTEER),
    )
    assert other.status_code == 403
    shelter = client.get(
        "/v1/claims", params={"shelter_id": SHELTER}, headers=as_("shelter", SHELTER)
    )
    assert shelter.status_code == 404  # shelter not seeded
    region = client.get(
        "/v1/claims",
        params={"region_id": "demo-north"},
        headers=as_("volunteer", VOLUNTEER),
    )
    assert region.status_code == 403

    monkeypatch.setenv("DEMO_COORDINATOR_ID", COORDINATOR)
    reset_settings()
    coord = client.get(
        "/v1/claims",
        params={"region_id": "demo-north"},
        headers=as_("coordinator", COORDINATOR),
    )
    assert coord.status_code == 404  # region not seeded


@pytest.mark.parametrize("action", ["pickup", "cancel"])
def test_transition_requires_volunteer_and_valid_id(ddb, action):
    missing = client.post(
        f"/v1/claims/{CLAIM}/{action}", headers=as_("volunteer", VOLUNTEER)
    )
    assert missing.status_code == 404
    assert (
        client.post(
            f"/v1/claims/{CLAIM}/{action}", headers=as_("shelter", SHELTER)
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/v1/claims/nope/{action}", headers=as_("volunteer", VOLUNTEER)
        ).status_code
        == 422
    )


def test_deliver_and_confirm_bodies(ddb):
    v = as_("volunteer", VOLUNTEER)
    assert (
        client.post(
            f"/v1/claims/{CLAIM}/deliver", json={"qty_reported": 10}, headers=v
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/v1/claims/{CLAIM}/deliver", json={"qty_reported": 0}, headers=v
        ).status_code
        == 422
    )
    s = as_("shelter", SHELTER)
    assert (
        client.post(
            f"/v1/claims/{CLAIM}/confirm", json={"qty_received": 9}, headers=s
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/v1/claims/{CLAIM}/confirm", json={"qty_received": 9}, headers=v
        ).status_code
        == 403
    )


def test_p1_reads_are_owner_only():
    v = as_("volunteer", VOLUNTEER)
    assert (
        client.get(
            "/v1/alerts", params={"volunteer_id": VOLUNTEER}, headers=v
        ).status_code
        == 501
    )
    assert (
        client.get(
            "/v1/alerts", params={"volunteer_id": OTHER_VOLUNTEER}, headers=v
        ).status_code
        == 403
    )
    params = {"volunteer_id": VOLUNTEER, "lat": 28.6, "lon": 77.2}
    other = {**params, "volunteer_id": OTHER_VOLUNTEER}
    assert client.get("/v1/runs/suggest", params=other, headers=v).status_code == 403
    bad = {**params, "lat": 95}
    assert client.get("/v1/runs/suggest", params=bad, headers=v).status_code == 422


def test_intake_is_point_only():
    body = {"point_id": POINT, "text": "20 kambal"}
    assert (
        client.post(
            "/v1/intake/parse", json=body, headers=as_("point", POINT)
        ).status_code
        == 501
    )
    assert (
        client.post(
            "/v1/intake/parse", json=body, headers=as_("volunteer", VOLUNTEER)
        ).status_code
        == 403
    )


def test_invariant_health_is_coordinator_only(ddb, monkeypatch):
    params = {"region_id": "demo-north"}
    assert (
        client.get(
            "/v1/health/invariant", params=params, headers=as_("volunteer", VOLUNTEER)
        ).status_code
        == 403
    )
    monkeypatch.setenv("DEMO_COORDINATOR_ID", COORDINATOR)
    reset_settings()
    response = client.get(
        "/v1/health/invariant", params=params, headers=as_("coordinator", COORDINATOR)
    )
    assert response.status_code == 404  # region not seeded


def test_board_requires_an_actor(ddb):
    params = {"region_id": "demo-north"}
    assert client.get("/v1/board", params=params).status_code == 403
    assert (
        client.get(
            "/v1/board", params=params, headers=as_("volunteer", VOLUNTEER)
        ).status_code
        == 404
    )
