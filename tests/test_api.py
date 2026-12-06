from fastapi.testclient import TestClient

from tradelab.api import app


def test_dashboard_endpoints_respond_on_empty_db():
    c = TestClient(app)
    assert c.get("/").status_code == 200
    s = c.get("/api/summary").json()
    assert s["account"]["start"] == 1_000_000
    assert "Not investment advice" in s["disclaimer"]
    for u in ("/api/predictions", "/api/trades", "/api/setups", "/api/calendar", "/api/log", "/api/report"):
        assert c.get(u).status_code == 200, u
