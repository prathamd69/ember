from fastapi.testclient import TestClient

from app.main import app, handler

client = TestClient(app)


def test_regions_fails_explicitly_until_wired():
    response = client.get("/v1/regions")
    assert response.status_code == 501
    assert response.json()["error"]["code"] == "NOT_IMPLEMENTED"


def test_regions_route_is_in_openapi():
    schema = client.get("/openapi.json").json()
    assert "get" in schema["paths"]["/v1/regions"]


def test_lambda_handler_is_callable():
    assert callable(handler)
