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
    for u in ("/api/calls", "/api/where-money", "/api/fno/desk", "/api/lab", "/manifest.json", "/sw.js", "/icon.svg"):
        assert c.get(u).status_code == 200, u
    assert c.get("/api/search?q=RELI").status_code == 200
    assert "error" in c.get("/api/profile/NOSUCH?online=false").json()


def test_the_page_has_no_script_error(tmp_path):
    """One stray quote in a text stops the whole website (this happened on 29 Dec 2026)."""
    import re
    import shutil
    import subprocess
    from pathlib import Path

    import pytest

    import tradelab
    if not shutil.which("node"):
        pytest.skip("needs node")
    page = (Path(tradelab.__file__).parent / "web" / "index.html").read_text()
    for i, m in enumerate(re.finditer(r"<script>(.*?)</script>", page, re.S)):
        f = tmp_path / f"{i}.js"
        f.write_text(m.group(1))
        r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, r.stderr[:600]


def test_lan_token_blocks_other_hosts(monkeypatch):
    monkeypatch.setenv("TRADELAB_TOKEN", "secret-token")
    c = TestClient(app, client=("192.168.1.50", 5000))
    assert c.get("/api/summary").status_code == 401
    assert c.get("/api/summary?t=wrong").status_code == 401
    r = c.get("/?t=secret-token", follow_redirects=False)
    assert r.status_code in (302, 307) and "tl_t" in r.headers.get("set-cookie", "")
