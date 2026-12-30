#!/bin/bash
# Run a lab command in a cloud session, without a phone or laptop. The data stays outside the repository, because the repository is public.
#   scripts/cloud.sh online                      everything of the website that is due now
#   scripts/cloud.sh paper-now --short HEROMOTORS,IIFL --long CUPID,MCX
#   scripts/cloud.sh cloud-day --old ~/tradelab-cloud/old.json --sessions 2026-12-29
set -e
cd "$(dirname "$0")/.."
ROOT="${TRADELAB_CLOUD:-$HOME/tradelab-cloud}"
mkdir -p "$ROOT/config"
cp config/settings.toml "$ROOT/config/settings.toml"
if ! "$ROOT/venv/bin/python" -c "import pandas, numpy, httpx, cryptography" 2>/dev/null; then
  python3 -m venv "$ROOT/venv"
  "$ROOT/venv/bin/python" -m pip install -q -r requirements-online.txt
fi
TRADELAB_ROOT="$ROOT" exec "$ROOT/venv/bin/python" -W ignore -m tradelab "$@"
