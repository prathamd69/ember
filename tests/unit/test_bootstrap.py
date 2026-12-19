from fastapi.testclient import TestClient

from app.main import app, handler

client = TestClient(app)


def test_list_regions_returns_empty_list():
    response = client.get("/v1/regions")
    assert response.status_code == 200
    assert response.json() == []


def test_regions_route_is_in_openapi():
    schema = client.get("/openapi.json").json()
    assert "get" in schema["paths"]["/v1/regions"]


def test_lambda_handler_is_callable():
    assert callable(handler)
