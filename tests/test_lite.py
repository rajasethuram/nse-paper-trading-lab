"""The dependency-free website used on the phone must answer like the FastAPI one."""
import importlib.util
import json
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

from tradelab import lite

API = Path(lite.__file__).with_name("api.py")


@pytest.fixture()
def app(monkeypatch):
    with monkeypatch.context() as mp:
        for m in ("fastapi", "fastapi.responses"):
            mp.setitem(sys.modules, m, None)                 # as on the phone: import fails
        spec = importlib.util.spec_from_file_location("tradelab.api_on_phone", API)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    assert isinstance(mod.app, lite.FastAPI)
    return mod.app


def test_same_answers_as_fastapi(app, con):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import tradelab.api as real
    c = TestClient(real.app, client=("127.0.0.1", 5000))
    for url in ("/", "/manifest.json", "/icon.svg", "/api/log?limit=5", "/api/trades?status=open&limit=3",
                "/api/journal", "/api/momentum-book", "/api/lab", "/api/calls", "/api/guards", "/api/calendar", "/api/setups", "/api/search?q=T", "/api/report"):
        r = c.get(url)
        status, kind, body = app.handle(url)
        assert status == r.status_code == 200, url
        assert kind.split(";")[0] == r.headers["content-type"].split(";")[0], url
        assert (json.loads(body) == r.json()) if kind == "application/json" else (body == r.content), url


def test_bad_requests_and_odd_numbers():
    a = lite.FastAPI()

    @a.get("/x/{name}")
    def x(name: str, n: "int" = 1, flag: "bool" = False):
        return {"name": name, "n": n, "flag": flag, "nan": float("nan")}

    @a.get("/boom")
    def boom():
        raise RuntimeError("no")
    assert json.loads(a.handle("/x/M%26M?n=3&flag=true")[2]) == {"name": "M&M", "n": 3, "flag": True, "nan": None}
    assert a.handle("/x/a?n=abc")[0] == 422
    assert a.handle("/nope")[0] == 404 and a.handle("/boom")[0] == 500


def test_serves_over_http_on_this_device_only(app, monkeypatch):
    made = []
    real = lite.ThreadingHTTPServer
    monkeypatch.setattr(lite, "ThreadingHTTPServer", lambda addr, h: made.append(real(addr, h)) or made[0])
    t = threading.Thread(target=lite.run, args=(app, 0), daemon=True)
    t.start()
    while not made:
        pass
    host, port = made[0].server_address
    assert host == "127.0.0.1"
    assert b"NSE Paper Trading Lab" in urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10).read()
    made[0].shutdown()
