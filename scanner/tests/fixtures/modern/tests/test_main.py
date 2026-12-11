from fastapi.testclient import TestClient

from app.main import app


def test_get_order_returns_status():
    client = TestClient(app)
    res = client.get("/orders/42")
    assert res.status_code == 200
    assert res.json()["status"] == "packed"
    assert "x-request-id" in res.headers
