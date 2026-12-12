from fastapi.testclient import TestClient

from tradelab.api import app


def test_dashboard_endpoints_respond_on_empty_db():
    c = TestClient(app)
    assert c.get("/").status_code == 200
    s = c.get("/api/summary").json()
    assert s["account"]["start"] == 3_000_000          # intraday Rs 10L + swing Rs 20L books
    assert "Not investment advice" in s["disclaimer"]
    for u in ("/api/predictions", "/api/trades", "/api/setups", "/api/calendar", "/api/log", "/api/report"):
        assert c.get(u).status_code == 200, u


def test_new_views_respond_and_pwa_files_served():
    c = TestClient(app)
    for u in ("/api/calls", "/api/fno/desk", "/api/lab", "/manifest.json", "/sw.js", "/icon.svg"):
        assert c.get(u).status_code == 200, u
    assert c.get("/api/search?q=RELI").status_code == 200
    assert "error" in c.get("/api/profile/NOSUCH?online=false").json()


def test_lan_token_blocks_other_hosts(monkeypatch):
    monkeypatch.setenv("TRADELAB_TOKEN", "secret-token")
    c = TestClient(app, client=("192.168.1.50", 5000))
    assert c.get("/api/summary").status_code == 401
    assert c.get("/api/summary?t=wrong").status_code == 401
    r = c.get("/?t=secret-token", follow_redirects=False)
    assert r.status_code in (302, 307) and "tl_t" in r.headers.get("set-cookie", "")
