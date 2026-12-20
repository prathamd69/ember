from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.errors import register_error_handlers
from core.errors import InsufficientStock, NotFound


class Body(BaseModel):
    qty: int


def make_client() -> TestClient:
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/stock")
    def stock():
        raise InsufficientStock(details={"available": 3})

    @app.get("/missing")
    def missing():
        raise NotFound()

    @app.get("/boom")
    def boom():
        raise RuntimeError("secret table name ember-dev-stock")

    @app.post("/body")
    def body(payload: Body):
        return payload

    return TestClient(app, raise_server_exceptions=False)


def test_domain_error_shape():
    response = make_client().get("/stock")
    assert response.status_code == 409
    assert response.json() == {
        "error": {
            "code": "INSUFFICIENT_STOCK",
            "message": "The point has fewer units available than requested.",
            "details": {"available": 3},
        }
    }


def test_not_found_is_404():
    response = make_client().get("/missing")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_unexpected_error_does_not_leak():
    response = make_client().get("/boom")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "ember-dev-stock" not in response.text


def test_validation_stays_422():
    response = make_client().post("/body", json={"qty": "abc"})
    assert response.status_code == 422
    assert "detail" in response.json()
