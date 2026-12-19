from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.auth import Actor, Role, ensure_self, get_actor, require_roles
from app.errors import register_error_handlers
from core.config import reset_settings
from core.errors import Forbidden

VOLUNTEER_ID = "30000000-0000-4000-8000-000000000001"
COORDINATOR_ID = "50000000-0000-4000-8000-000000000001"


def make_client() -> TestClient:
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/me")
    def me(actor: Annotated[Actor, Depends(get_actor)]):
        return {"role": actor.role, "user_id": actor.user_id}

    @app.get("/volunteer-only")
    def volunteer_only(actor: Annotated[Actor, Depends(require_roles(Role.VOLUNTEER))]):
        return {"ok": True}

    return TestClient(app)


def headers(role: str, user_id: str) -> dict:
    return {"X-Role": role, "X-User-Id": user_id}


def test_valid_volunteer():
    response = make_client().get("/me", headers=headers("volunteer", VOLUNTEER_ID))
    assert response.status_code == 200
    assert response.json() == {"role": "volunteer", "user_id": VOLUNTEER_ID}


@pytest.mark.parametrize(
    "hdrs",
    [
        {},
        {"X-Role": "volunteer"},
        headers("admin", VOLUNTEER_ID),
        headers("volunteer", "not-a-uuid"),
        headers("volunteer", "3a000000-0000-4000-8000-00000000000a".upper()),
        headers("volunteer", "30000000-0000-1000-8000-000000000001"),  # UUIDv1
    ],
)
def test_bad_identity_is_403(hdrs):
    response = make_client().get("/me", headers=hdrs)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_coordinator_requires_allowlist(monkeypatch):
    client = make_client()
    assert (
        client.get("/me", headers=headers("coordinator", COORDINATOR_ID)).status_code
        == 403
    )

    monkeypatch.setenv("DEMO_COORDINATOR_ID", COORDINATOR_ID)
    reset_settings()
    assert (
        client.get("/me", headers=headers("coordinator", COORDINATOR_ID)).status_code
        == 200
    )
    assert (
        client.get("/me", headers=headers("coordinator", VOLUNTEER_ID)).status_code
        == 403
    )


def test_wrong_role_is_403():
    client = make_client()
    point_id = "10000000-0000-4000-8000-000000000001"
    assert (
        client.get("/volunteer-only", headers=headers("point", point_id)).status_code
        == 403
    )
    assert (
        client.get(
            "/volunteer-only", headers=headers("volunteer", VOLUNTEER_ID)
        ).status_code
        == 200
    )


def test_ensure_self():
    actor = Actor(role=Role.VOLUNTEER, user_id=VOLUNTEER_ID)
    ensure_self(actor, VOLUNTEER_ID)
    with pytest.raises(Forbidden):
        ensure_self(actor, "30000000-0000-4000-8000-000000000002")
