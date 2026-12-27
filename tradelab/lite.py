"""Tiny stand-in for FastAPI + uvicorn, standard library only.

The phone (Termux) has no ready-made FastAPI packages, so the website runs on this there. It supports just what
api.py uses: GET routes with {path} and ?query parameters, files, plain text and JSON. It listens on 127.0.0.1
only: Wi-Fi mode (`serve --lan`) needs the token check, which needs the real FastAPI.
"""
from __future__ import annotations

import inspect
import json
import math
import mimetypes
import re
import traceback
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit


class Request:                                   # names api.py imports; only used by the Wi-Fi token check
    pass


class _Response:
    def __init__(self, content=None, status_code: int = 200, media_type: str | None = None):
        self.content, self.status_code, self.media_type = content, status_code, media_type


class JSONResponse(_Response):
    pass


class RedirectResponse(_Response):
    pass


class PlainTextResponse(_Response):
    pass


class FileResponse(_Response):
    def __init__(self, path, media_type: str | None = None):
        super().__init__(Path(path), 200, media_type or mimetypes.guess_type(str(path))[0])


class BadParam(ValueError):
    pass


def _clean(x):
    """JSON-safe copy: numpy numbers to plain ones, NaN / infinity to null, dates to text."""
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [_clean(v) for v in x]
    if hasattr(x, "tolist"):
        return _clean(x.tolist())
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, date):
        return x.isoformat()
    return x if x is None or isinstance(x, (str, int, bool)) else str(x)


def _convert(name: str, value: str, annotation) -> object:
    kind = str(annotation).split("|")[0].strip()
    try:
        if kind == "int":
            return int(value)
        if kind == "float":
            return float(value)
        if kind == "bool":
            return {"true": True, "1": True, "yes": True, "on": True,
                    "false": False, "0": False, "no": False, "off": False}[value.lower()]
    except (ValueError, KeyError):
        raise BadParam(f"{name} must be {kind}") from None
    return value


class FastAPI:
    def __init__(self, **_):
        self.routes = []

    def middleware(self, _kind):
        return lambda fn: fn

    def get(self, path: str, response_class=None, **_):
        rx = re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", path) + "$")

        def add(fn):
            self.routes.append((rx, fn, response_class))
            return fn
        return add

    def handle(self, url: str) -> tuple[int, str, bytes]:
        """(status, content type, body) for a GET of `url`."""
        parts = urlsplit(url)
        for rx, fn, cls in self.routes:
            m = rx.match(parts.path)
            if not m:
                continue
            given = {k: v[-1] for k, v in parse_qs(parts.query, keep_blank_values=True).items()}
            given.update({k: unquote(v) for k, v in m.groupdict().items()})
            try:
                args = {}
                for name, p in inspect.signature(fn).parameters.items():
                    if name in given:
                        args[name] = _convert(name, given[name], p.annotation)
                    elif p.default is inspect.Parameter.empty:
                        raise BadParam(f"{name} is required")
                return self._render(fn(**args), cls)
            except BadParam as exc:
                return self._render(JSONResponse({"error": str(exc)}, 422), None)
            except Exception:  # noqa: BLE001  - one broken page must not stop the site
                traceback.print_exc()
                return 500, "text/plain; charset=utf-8", b"Internal Server Error"
        return self._render(JSONResponse({"error": "not found"}, 404), None)

    @staticmethod
    def _render(out, cls) -> tuple[int, str, bytes]:
        status = 200
        if isinstance(out, FileResponse):
            return 200, out.media_type or "application/octet-stream", out.content.read_bytes()
        if isinstance(out, _Response):
            cls, status, out = type(out), out.status_code, out.content
        if cls is PlainTextResponse:
            return status, "text/plain; charset=utf-8", str(out).encode()
        return status, "application/json", json.dumps(_clean(out), ensure_ascii=False).encode()


def run(app: FastAPI, port: int) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status, kind, body = app.handle(self.path)
            try:
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass                              # the browser left the page

        def log_message(self, *_):
            pass

    print(f"website: http://127.0.0.1:{port} (this device only)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
