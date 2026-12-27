#!/bin/zsh
# Install the Mac schedule (Mon-Fri, IST): 08:40 holidays, 09:10 live loop (failover runner), 15:45 archive,
# 16:15 report, 19:00 end-of-day (retry 21:30), 08:30 code update. The website is always on:
# http://localhost:8766 (restarted if it stops). Jobs run only while the Mac is awake.
# Optional, needs your password: wake the Mac at 08:35 on weekdays
#   sudo pmset repeat wakeorpoweron MTWRF 08:35:00
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/scripts/launchd"
DST="$HOME/Library/LaunchAgents"
mkdir -p "$DST" "$ROOT/logs"
pkill -f "tradelab serve --port 8766" 2>/dev/null || true      # an older copy started by hand
for f in "$SRC"/*.plist; do
  name=$(basename "$f")
  launchctl bootout "gui/$(id -u)/${name%.plist}" 2>/dev/null || true
  sed "s|__ROOT__|$ROOT|g" "$f" > "$DST/$name"
  launchctl bootstrap "gui/$(id -u)" "$DST/$name"
  echo "installed ${name%.plist}"
done
for i in {1..20}; do curl -s -o /dev/null http://localhost:8766/ && break; sleep 1; done
open http://localhost:8766/#story
