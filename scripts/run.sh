#!/bin/zsh
# Run one tradelab job with the project venv and append its output to logs/<job>.log
# Usage: scripts/run.sh eod | live | archive | report | holidays
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
mkdir -p logs
JOB="$1"; shift
{
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') $JOB $*"
  "$ROOT/.venv/bin/python" -m tradelab "$JOB" "$@"
  echo "=== exit $?"
} >> "logs/$JOB.log" 2>&1
# Mac notification after the evening and report jobs
if [[ "$JOB" == "eod" || "$JOB" == "report" ]]; then
  MSG=$("$ROOT/.venv/bin/python" -c "from datetime import date; from tradelab.db import session; from tradelab.report import short_summary
with session() as c: print(short_summary(c, date.today()))" 2>/dev/null)
  osascript -e "display notification \"${MSG//\"/}\" with title \"Paper Trading Lab\"" 2>/dev/null || true
fi
