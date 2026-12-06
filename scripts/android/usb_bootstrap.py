"""Set up the phone over the USB cable, no storage permission needed (Play Store Termux).

Run on the Mac:  python scripts/android/usb_bootstrap.py
It runs `adb reverse tcp:8799 tcp:8799` and serves, on 127.0.0.1 only:
  /go           the script the phone runs:  curl -s localhost:8799/go | bash
  /setup.sh     scripts/android/setup.sh
  /state.key    the results key (served once, then removed from memory)
and accepts PUT /phone_key.pub and /setup_keys.log back from the phone (saved under logs/phone/).
"""
import http.server
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "logs" / "phone"
OUT.mkdir(parents=True, exist_ok=True)
KEY = (Path.home() / ".tradelab" / "state.key").read_text().strip()
GO = """set -e
mkdir -p ~/.tradelab ~/.ssh
curl -sf localhost:8799/setup.sh -o ~/setup.sh
[ -s ~/.tradelab/state.key ] || { curl -sf localhost:8799/state.key -o ~/.tradelab/state.key && chmod 600 ~/.tradelab/state.key; }
echo "Installing (about 10-20 minutes). Keep Termux open."
yes | bash ~/setup.sh keys > ~/setup_keys.log 2>&1 || echo "SETUP HAD AN ERROR (log sent to the Mac)"
tail -3 ~/setup_keys.log
curl -sf -T ~/setup_keys.log localhost:8799/setup_keys.log || true
curl -sf -T ~/.ssh/id_ed25519.pub localhost:8799/phone_key.pub || true
echo "PHONE STEP 1 DONE - tell Claude"
"""
served = {"key": False}


class H(http.server.BaseHTTPRequestHandler):
    def _send(self, body: bytes, code: int = 200):
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/go":
            self._send(GO.encode())
        elif self.path == "/setup.sh":
            self._send((ROOT / "scripts" / "android" / "setup.sh").read_bytes())
        elif self.path == "/state.key" and not served["key"]:
            served["key"] = True
            self._send(KEY.encode())
        else:
            self._send(b"not found", 404)

    def do_PUT(self):
        name = Path(self.path).name
        if name in ("phone_key.pub", "setup_keys.log"):
            n = int(self.headers.get("Content-Length", 0))
            (OUT / name).write_bytes(self.rfile.read(n))
            print("received", name, flush=True)
            self._send(b"ok")
        else:
            self._send(b"no", 403)

    def log_message(self, *a):
        print(self.requestline, flush=True)


subprocess.run(["adb", "reverse", "tcp:8799", "tcp:8799"], check=True)
print("serving on 127.0.0.1:8799 (phone: curl -s localhost:8799/go | bash)", flush=True)
http.server.HTTPServer(("127.0.0.1", 8799), H).serve_forever()
